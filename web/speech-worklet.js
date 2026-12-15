class DwarapalaPCM extends AudioWorkletProcessor {
  process(inputs) {
    const channel = inputs[0]?.[0];
    if (channel) this.port.postMessage(channel);
    // The output stays silent. Only the microphone samples go to the recorder.
    return true;
  }
}

registerProcessor("dwarapala-pcm", DwarapalaPCM);
