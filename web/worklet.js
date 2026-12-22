// 在音频线程按浏览器自身的块大小采样，主界面绘制不参与取样。
class InputBlocks extends AudioWorkletProcessor {
  process(inputs) {
    const x = inputs[0][0]
    if (x) this.port.postMessage(x)
    return true
  }
}
registerProcessor('input-blocks', InputBlocks)
