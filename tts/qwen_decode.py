"""为千问单句非流式合成复用 28 层解码图。训练和批量评测沿用标准前向。"""
import torch
from transformers import StaticCache
from transformers.modeling_outputs import BaseModelOutputWithPast


@torch.inference_mode()
def enable_decoder(api,capacity=640):
    talker=api.model.talker
    model=talker.model
    forward=model.forward
    table=model.codec_embedding.weight
    device=table.device
    slot=table.new_zeros(1,1,model.config.hidden_size)
    step=torch.zeros(1,dtype=torch.long,device=device)
    positions=step.view(1,1,1).expand(3,1,1)
    columns=torch.arange(capacity,device=device)
    cache=StaticCache(config=model.config,max_cache_len=capacity)

    def decode():
        mask=(columns<=step).view(1,1,1,-1)
        return forward(inputs_embeds=slot,attention_mask=mask,position_ids=positions,
                       cache_position=step,past_key_values=cache,use_cache=True,
                       output_hidden_states=False,return_dict=True).last_hidden_state

    # 一次只处理一条无填充的单句。已用位置覆盖，后续位置由显式四维掩码屏蔽。
    def copy_prefix(src,n):
        for old,new in zip(src.layers,cache.layers,strict=True):
            new.keys[:,:,:n].copy_(old.keys)
            new.values[:,:,:n].copy_(old.values)

    stream=torch.cuda.Stream()
    stream.wait_stream(torch.cuda.current_stream())
    with torch.cuda.stream(stream):
        for _ in range(3):
            decode()
        graph=torch.cuda.CUDAGraph()
        with torch.cuda.graph(graph,stream=stream):
            out=decode()
    torch.cuda.current_stream().wait_stream(stream)

    # 以原生逐帧解码为基准，保持矩阵形状和舍入路径一致。切换句长检查无跨句残留。
    checks=[]
    for n in (24,9):
        x=table[:n+3].unsqueeze(0)
        pre=forward(inputs_embeds=x[:,:n],use_cache=True,return_dict=True)
        copy_prefix(pre.past_key_values,n)
        for k in range(n,n+3):
            step.fill_(k)
            slot.copy_(x[:,k:k+1])
            ref=forward(inputs_embeds=slot,cache_position=step,position_ids=positions,
                        past_key_values=pre.past_key_values,use_cache=True,
                        return_dict=True).last_hidden_state
            graph.replay()
            sim=torch.nn.functional.cosine_similarity(out.float(),ref.float(),dim=-1).item()
            checks.append(sim)
            if not sim>.995:
                raise RuntimeError(f'解码校验失败 {n} / {k} cosine={sim:.6f}')
    print('decoder incremental checks',checks,flush=True)

    stats=dict(prefill=0,replay=0)
    state=dict(active=None,length=0)
    def dispatch(*args,**kwargs):
        x=kwargs.get('inputs_embeds')
        kv=kwargs.get('past_key_values')
        mask=kwargs.get('attention_mask')
        if (args or x is None or x.size(0)!=1 or mask is None or mask.ndim!=2
                or not kwargs.get('use_cache') or kwargs.get('output_attentions')
                or torch.is_grad_enabled()):
            state['active']=None
            return forward(*args,**kwargs)
        if x.shape[1]>1:
            state['active']=None
            result=forward(*args,**kwargs)
            n=x.shape[1]
            if n+400<=capacity and mask.size(1)==n and mask.all().item() and result.past_key_values is not None:
                copy_prefix(result.past_key_values,n)
                state.update(active=result.past_key_values,length=n)
                stats['prefill']+=1
            return result
        if kv is None or kv is not state['active']:
            return forward(*args,**kwargs)
        k=state['length']
        if k>=capacity or mask.size(1)!=k+1:
            raise ValueError('增量解码长度异常，请缩短文本')
        step.fill_(k)
        slot.copy_(x)
        graph.replay()
        state['length']=k+1
        stats['replay']+=1
        h=out.clone()
        # 本项目只消费最后层语音向量，外层生成循环仍负责采样与停止判断。
        return BaseModelOutputWithPast(last_hidden_state=h,past_key_values=kv,hidden_states=(h,))
    # CUDA Graph 只记录指针。函数返回后必须继续持有掩码列索引等捕获输入，
    # 否则分配器可在下一句合成时复用它们的地址。
    dispatch.graph_inputs=(slot,step,positions,columns,cache)
    model.forward=dispatch
    return stats
