"""只加速单句 12Hz 语音的固定 15 步残差码预测。其他采样选项交给原模型。"""
from types import SimpleNamespace
import torch


@torch.inference_mode()
def enable(api):
    pred=api.model.talker.code_predictor
    original=pred.generate
    example=pred.get_input_embeddings()[0].weight.new_zeros((1,2,api.model.talker.config.hidden_size))
    example.normal_(0,.02)
    def run(greedy):
        cache=None
        token=None
        codes=[]
        for step in range(15):
            output=pred(inputs_embeds=example if not step else None,input_ids=token,
                        past_key_values=cache,use_cache=True,generation_steps=step,return_dict=True)
            cache=output.past_key_values
            logits=output.logits[:,-1,:].float()
            if greedy:
                token=logits.argmax(-1,keepdim=True)
            else:
                values,indices=logits.topk(50,dim=-1)
                prob=(values/.8).softmax(dim=-1)
                pick=(prob/torch.empty_like(prob).exponential_()).argmax(-1,keepdim=True)
                token=indices.gather(1,pick)
            codes.append(token)
        return torch.cat(codes,dim=-1)

    expected=original(inputs_embeds=example,max_new_tokens=15,do_sample=False,return_dict_in_generate=True).sequences
    if not torch.equal(run(True),expected):
        raise RuntimeError('残差码预测与原模型不一致')
    stream=torch.cuda.Stream()
    stream.wait_stream(torch.cuda.current_stream())
    with torch.cuda.stream(stream):
        for _ in range(2):
            run(False)
        graph=torch.cuda.CUDAGraph()
        with torch.cuda.graph(graph,stream=stream):
            result=run(False)
    torch.cuda.current_stream().wait_stream(stream)
    def dispatch(*args,**kw):
        x=kw.get('inputs_embeds')
        if (args or x is None or x.shape!=example.shape or kw.get('max_new_tokens')!=15 or
            not kw.get('do_sample') or kw.get('top_k')!=50 or kw.get('top_p')!=1.0 or
            kw.get('temperature')!=.8 or not kw.get('return_dict_in_generate')):
            if not dispatch.stats['fallback']:
                print('Residual fallback',[(k,v) for k,v in kw.items() if k!='inputs_embeds'],flush=True)
            dispatch.stats['fallback']+=1
            return original(*args,**kw)
        dispatch.stats['replay']+=1
        example.copy_(x)
        graph.replay()
        return SimpleNamespace(sequences=result.clone())
    dispatch.stats=dict(replay=0,fallback=0)
    pred.generate=dispatch
