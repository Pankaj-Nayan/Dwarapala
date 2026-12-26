/* Granite Speech microphone: record a short 16 kHz PCM clip for local transcription,
   and hand over to browser speech when Granite Speech is unavailable, fails or non-English is chosen. */
(function () {
  "use strict";

  var rate = 16000;
  var maxSeconds = 15;

  async function normalize(chunks, frames, sourceRate) {
    if (!frames || sourceRate === rate) return wave(chunks, frames);
    var targetFrames = Math.min(maxSeconds * rate, Math.floor(frames * rate / sourceRate));
    if (!targetFrames) return wave([], 0);
    var offline = new OfflineAudioContext(1, targetFrames, rate);
    var input = offline.createBuffer(1, frames, sourceRate);
    var offset = 0;
    chunks.forEach(function (chunk) {
      input.copyToChannel(chunk, 0, offset);
      offset += chunk.length;
    });
    var source = offline.createBufferSource();
    source.buffer = input;
    source.connect(offline.destination);
    source.start();
    var rendered = await offline.startRendering();
    return wave([rendered.getChannelData(0)], targetFrames);
  }

  function wave(chunks, frames) {
    var bytes = new ArrayBuffer(44 + frames * 2);
    var view = new DataView(bytes);
    function label(offset, text) {
      for (var i = 0; i < text.length; i++) view.setUint8(offset + i, text.charCodeAt(i));
    }
    label(0, "RIFF");
    view.setUint32(4, bytes.byteLength - 8, true);
    label(8, "WAVEfmt ");
    view.setUint32(16, 16, true);
    view.setUint16(20, 1, true);
    view.setUint16(22, 1, true);
    view.setUint32(24, rate, true);
    view.setUint32(28, rate * 2, true);
    view.setUint16(32, 2, true);
    view.setUint16(34, 16, true);
    label(36, "data");
    view.setUint32(40, frames * 2, true);
    var offset = 44;
    chunks.forEach(function (chunk) {
      for (var i = 0; i < chunk.length; i++) {
        var sample = Math.max(-1, Math.min(1, chunk[i]));
        view.setInt16(offset, sample * (sample < 0 ? 32768 : 32767), true);
        offset += 2;
      }
    });
    return bytes;
  }

  window.DWARAPALA_GRANITE_MIC = function (button, status, options) {
    var context, stream, timer, frames, chunks, sourceRate, limit;
    var phase = "idle";
    var graniteConfigured = false;
    var checked = false; // true once the server has said whether Granite Speech is there
    var browserAudioSupported = Boolean(
      navigator.mediaDevices && window.AudioContext && window.AudioWorkletNode && window.OfflineAudioContext
    );

    function release() {
      clearTimeout(timer);
      if (stream) stream.getTracks().forEach(function (track) { track.stop(); });
      if (context && context.state !== "closed") context.close().catch(function () {});
      context = stream = null;
    }

    function show(message, disabled, label) {
      status.textContent = message;
      button.disabled = disabled;
      button.textContent = label || "Mic";
      button.classList.toggle("listening", phase === "recording");
    }

    function canUseGraniteNow() {
      if (!graniteConfigured || !browserAudioSupported) return false;
      if (typeof options.shouldUseGranite === "function" && !options.shouldUseGranite()) return false;
      return true;
    }

    function syncReadyState() {
      if (phase !== "idle" || options.isListening()) return;
      options.onEngine(canUseGraniteNow());
      if (canUseGraniteNow()) {
        show("Microphone ready · Granite Speech · English", false);
        return;
      }
      var reason = !browserAudioSupported
        ? "AudioWorklet recording unavailable in this browser."
        : !graniteConfigured
          ? "Granite Speech model or runtime unavailable."
          : "Granite Speech supports English only.";
      // Browser speech needs no server check, so the button works from the start.
      if (options.onFallbackReady(checked ? reason : "")) return;
      if (!checked) return;
      show(reason + " You can type your order.", true);
      options.onNoVoice(graniteConfigured && browserAudioSupported);
    }

    async function finish() {
      if (phase !== "recording") return;
      phase = "processing";
      release();
      var recordedFrames = frames;
      var recordedRate = sourceRate;
      var recordedChunks = chunks;
      if (!recordedFrames || (recordedFrames / (recordedRate || rate)) < 0.2) {
        phase = "idle";
        chunks = [];
        show("Recording too short. Speak for at least 0.5 seconds.", false);
        return;
      }
      show("Processing with Granite Speech…", true);
      try {
        var result = await options.transcribe(await normalize(recordedChunks, recordedFrames, recordedRate));
        options.review(result.text);
        show("Transcription complete (Granite Speech). Review it before sending.", false);
      } catch (err) {
        // 401, 413 and 422 are about this request; anything else means Granite Speech is not working.
        if (err && [401, 413, 422].indexOf(err.status) === -1 && options.browserSpeech()) {
          if (err.status !== 429) graniteConfigured = false; // 429: only busy, try it again next time
          phase = "idle";
          show("", false);
          options.fallbackClick("Granite Speech is not working. Please say it again: ");
          return;
        }
        show((err && err.message) || "Recognition failed. Please try again.", false);
      } finally {
        phase = "idle";
        chunks = [];
      }
    }

    button.addEventListener("click", async function () {
      if (phase === "recording") { finish(); return; }
      if (phase !== "idle") return;

      if (!canUseGraniteNow()) {
        options.fallbackClick();
        return;
      }

      if (!options.canStart()) return;

      phase = "starting";
      show("Waiting for microphone permission…", true);
      try {
        // Create the context in the click handler so autoplay policy can unlock it.
        context = new AudioContext();
        stream = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1 } });
        await context.resume();
        sourceRate = context.sampleRate;
        limit = maxSeconds * sourceRate;
        await context.audioWorklet.addModule(new URL("speech-worklet.js", document.baseURI));
        var source = context.createMediaStreamSource(stream);
        var recorder = new AudioWorkletNode(context, "dwarapala-pcm");
        frames = 0;
        chunks = [];
        recorder.port.onmessage = function (event) {
          if (phase !== "recording") return;
          var chunk = event.data.subarray(0, limit - frames);
          chunks.push(chunk);
          frames += chunk.length;
          if (frames >= limit) finish();
        };
        source.connect(recorder).connect(context.destination);
        phase = "recording";
        show("Listening and recording for Granite Speech (English)…", false, "Stop recording");
        timer = setTimeout(finish, 15000);
      } catch (err) {
        release();
        phase = "idle";
        if (["NotAllowedError", "NotFoundError", "NotReadableError"].indexOf(err.name) === -1 && options.browserSpeech()) {
          graniteConfigured = false;
          show("", false);
          options.fallbackClick();
          return;
        }
        show(err.name === "NotAllowedError" ? "Microphone permission denied."
          : err.name === "NotFoundError" ? "No microphone found. You can type your order."
          : err.name === "NotReadableError" ? "Microphone unavailable or in use. You can type your order."
          : "Could not start the microphone. You can type your order.", false);
      }
    });
    window.addEventListener("pagehide", release);

    syncReadyState();
    options.availability().then(function (data) {
      return Boolean(data && data.configured);
    }, function () {
      return false;
    }).then(function (configured) {
      graniteConfigured = configured;
      checked = true;
      syncReadyState();
    });

    return { refresh: syncReadyState };
  };
})();
