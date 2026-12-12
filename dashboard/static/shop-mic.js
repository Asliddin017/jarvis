// Hands the microphone's samples to shop.js. A file of its own because an audio
// worklet is loaded by address.
class Mic extends AudioWorkletProcessor {
  process(inputs) {
    const c = inputs[0] && inputs[0][0];
    if (c) this.port.postMessage(c.slice());
    return true;
  }
}
registerProcessor('mic', Mic);
