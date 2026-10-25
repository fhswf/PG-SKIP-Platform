// Browser backpressure: capture the newest video frame only after the prior
// acknowledgement. Explicit paused photos use a separate unannotated canvas.
// No frame queue or automatic recording; persistence needs developer approval.
export default function ({parentElement, data, setTriggerValue}) {
  let state = parentElement.__visionCamera;
  if (!state) {
    const video = parentElement.querySelector('video');
    const output = parentElement.querySelector('.result');
    const capture = document.createElement('canvas');
    const start = parentElement.querySelector('.start');
    const pause = parentElement.querySelector('.pause');
    const resume = parentElement.querySelector('.resume');
    const stop = parentElement.querySelector('.stop');
    const status = parentElement.querySelector('.status');
    const decision = parentElement.querySelector('.decision');
    const metrics = parentElement.querySelector('.metrics');
    state = {video, output, capture, start, stop, pause, resume, status, decision, metrics,
      paused: false, photoId: null,
      stream: null, pending: null, timer: null, active: false, starting: false,
      disposed: false, sequence: 0, lastSent: -Infinity, lastResult: null};
    parentElement.__visionCamera = state;

    state.halt = (message, notify = true) => {
      state.paused = false;
      state.photoId = null;
      state.pause.disabled = state.resume.disabled = true;
      state.active = false;
      state.starting = false;
      clearInterval(state.timer);
      state.timer = null;
      if (state.stream) state.stream.getTracks().forEach(track => track.stop());
      state.stream = null;
      state.video.srcObject = null;
      state.pending = null;
      state.output.width = state.capture.width = 0;
      state.decision.textContent = '';
      state.metrics.textContent = '';
      state.status.textContent = message;
      state.start.disabled = false;
      state.stop.disabled = true;
      if (notify && !state.disposed) state.emit('stopped', Date.now());
    };
    state.tick = () => {
      if (!state.active || state.paused || !state.data.model || document.hidden) return;
      const now = performance.now();
      if (state.pending) {
        if (now - state.pending.sent > 45000) {
          state.halt('Keine Antwort vom Server. Verbindung prüfen und Kamera neu starten.');
        }
        return;
      }
      if (now - state.lastSent < state.data.interval_ms || state.video.readyState < 2) return;
      const width = state.video.videoWidth, height = state.video.videoHeight;
      if (!width || !height) return;
      const scale = Math.min(1, state.data.max_edge / Math.max(width, height));
      state.capture.width = Math.max(1, Math.round(width * scale));
      state.capture.height = Math.max(1, Math.round(height * scale));
      state.capture.getContext('2d').drawImage(state.video, 0, 0, state.capture.width, state.capture.height);
      const jpeg = state.capture.toDataURL('image/jpeg', 0.8).split(',')[1];
      if (!jpeg || jpeg.length > Math.ceil(state.data.max_bytes / 3) * 4) {
        state.halt('Das Kamerabild überschreitet das Übertragungslimit.');
        return;
      }
      state.lastSent = now;
      state.pending = {sequence: ++state.sequence, sent: now};
      state.status.textContent = 'Live-Prüfung läuft …';
      state.emit('frame', {stream: state.id, sequence: state.sequence, jpeg});
    };
    state.start.onclick = async () => {
      if (state.active || state.starting) return;
      if (!window.isSecureContext) {
        state.status.textContent = 'Kamerazugriff benötigt HTTPS oder localhost. Diese HTTP-Adresse ist kein sicherer Browser-Kontext.';
        return;
      }
      if (!navigator.mediaDevices?.getUserMedia) {
        state.status.textContent = 'Dieser Browser unterstützt den Kamerazugriff nicht. Bitte einen aktuellen Browser verwenden.';
        return;
      }
      state.starting = true;
      state.start.disabled = true;
      state.stop.disabled = false;
      state.status.textContent = 'Bitte Kamerazugriff im Browser erlauben.';
      const attempt = ++state.sequence;
      try {
        const stream = await navigator.mediaDevices.getUserMedia({
          audio: false,
          video: {width: {ideal: state.data.capture_enabled ? 1920 : 640}, height: {ideal: state.data.capture_enabled ? 1080 : 480}, frameRate: {ideal: 15, max: 30}, facingMode: {ideal: 'environment'}}
        });
        if (state.disposed || !state.starting || attempt !== state.sequence) {
          stream.getTracks().forEach(track => track.stop());
          return;
        }
        state.stream = stream;
        state.video.srcObject = stream;
        await state.video.play();
        if (state.disposed || !state.starting || attempt !== state.sequence) return;
        state.id = crypto.randomUUID();
        state.active = true;
        state.starting = false;
        state.lastResult = null;
        state.pause.disabled = !state.data.capture_enabled;
        state.status.textContent = state.data.model ? "Live-Prüfung läuft …" : "Kamera läuft. Pause / Foto aufnehmen zum Labeln wählen.";
        stream.getVideoTracks().forEach(track => {
          track.onended = () => state.halt('Die Kamera wurde getrennt. Bitte erneut starten.');
        });
        state.timer = setInterval(state.tick, state.data.interval_ms);
        state.tick();
      } catch (error) {
        if (state.disposed || !state.starting || attempt !== state.sequence) return;
        const messages = {
          NotAllowedError: 'Kamerazugriff verweigert. Browserberechtigung und gegebenenfalls die Kamera-Richtlinie des Betreibers prüfen.',
          NotFoundError: 'Keine Kamera gefunden. Bitte eine Kamera verbinden.',
          NotReadableError: 'Die Kamera ist nicht lesbar oder wird von einer anderen Anwendung verwendet.',
          OverconstrainedError: 'Die Kamera unterstützt die angefragten Einstellungen nicht.'
        };
        state.halt(messages[error.name] || 'Die Kamera konnte nicht gestartet werden. Browser und Kameraverbindung prüfen.');
      }
    };
    state.resumePhoto = () => {
      if (!state.paused || !state.active) return;
      const id = state.photoId;
      state.paused = false;
      state.photoId = null;
      state.output.width = 0;
      state.resume.disabled = true;
      state.pause.disabled = !state.data.capture_enabled;
      state.video.play().catch(() => state.halt('Die Kamera konnte nicht fortgesetzt werden.'));
      state.status.textContent = 'Kamera fortgesetzt; ungespeicherte Aufnahme verworfen.';
      state.emit('resumed', id);
      state.tick();
    };
    state.pause.onclick = () => {
      if (!state.active || state.paused || !state.data.capture_enabled || state.video.readyState < 2) return;
      const width = state.video.videoWidth, height = state.video.videoHeight;
      if (!width || !height) return;
      const scale = Math.min(1, state.data.photo_edge / Math.max(width, height));
      const photo = document.createElement('canvas');
      photo.width = Math.max(1, Math.round(width * scale));
      photo.height = Math.max(1, Math.round(height * scale));
      photo.getContext('2d').drawImage(state.video, 0, 0, photo.width, photo.height);
      const jpeg = photo.toDataURL('image/jpeg', 0.92).split(',')[1];
      if (!jpeg || jpeg.length > Math.ceil(state.data.photo_bytes / 3) * 4) {
        state.status.textContent = 'Das Foto überschreitet 2 MiB. Aufnahmebedingungen oder Kameraauflösung reduzieren.';
        return;
      }
      const sequence = ++state.sequence;
      state.photoId = state.id + '-' + sequence;
      state.paused = true;
      state.pending = null;
      state.video.pause();
      state.pause.disabled = true;
      state.resume.disabled = false;
      state.decision.textContent = '';
      state.metrics.textContent = '';
      state.output.width = photo.width;
      state.output.height = photo.height;
      state.output.getContext('2d').drawImage(photo, 0, 0);
      state.status.textContent = 'Pausiert. Foto unterhalb klassifizieren und ausdrücklich hinzufügen oder verwerfen.';
      state.emit('photo', {stream: state.id, sequence, jpeg});
      photo.width = 0;
    };
    state.resume.onclick = state.resumePhoto;
    state.stop.onclick = () => {
      ++state.sequence;
      state.halt('Kamera ist gestoppt.');
    };
    state.onHidden = () => { if (document.hidden && (state.active || state.starting)) state.halt('Kamera beim Verlassen des Tabs gestoppt.'); };
    state.onOffline = () => state.halt('Browser ist offline. Verbindung prüfen und Kamera erneut starten.');
    state.onPageHide = () => state.halt('Kamera ist gestoppt.', false);
    document.addEventListener('visibilitychange', state.onHidden);
    window.addEventListener('offline', state.onOffline);
    window.addEventListener('pagehide', state.onPageHide);
  }
  state.data = data;
  state.emit = setTriggerValue;
  state.pause.hidden = state.resume.hidden = !data.capture_enabled;
  if (state.paused && data.resume === state.photoId) state.resumePhoto();
  const ack = data.ack;
  if (!state.paused && ack?.fatal && (!ack.stream || ack.stream === state.id)) {
    state.halt(ack.fatal, false);
  } else if (!state.paused && state.active && state.pending && ack?.stream === state.id && ack.sequence === state.pending.sequence) {
    state.pending = null;
    if (!ack.busy) {
      // This canvas is still the exact frame awaiting acknowledgement. Never
      // draw old detections over the moving local video of the next workpiece.
      const canvas = state.output;
      canvas.width = state.capture.width;
      canvas.height = state.capture.height;
      const context = canvas.getContext('2d');
      context.drawImage(state.capture, 0, 0);
      context.strokeStyle = '#ff4058';
      context.fillStyle = '#ff4058';
      context.lineWidth = 2;
      context.font = '14px sans-serif';
      for (const {box, score} of ack.boxes) {
        const x = box.x_min * canvas.width, y = box.y_min * canvas.height;
        context.strokeRect(x, y, (box.x_max - box.x_min) * canvas.width, (box.y_max - box.y_min) * canvas.height);
        context.fillText('defect ' + score.toFixed(3), x + 3, Math.max(15, y - 4));
      }
      const now = performance.now();
      const fps = state.lastResult === null ? '–' : (1000 / (now - state.lastResult)).toFixed(1);
      state.lastResult = now;
      state.decision.textContent = ack.label + ' · Max. beobachteter Defektscore: ' + ack.score.toFixed(3);
      state.metrics.textContent = 'Modell ' + data.model.slice(0, 12) + ' · Threshold ' + data.threshold.toFixed(2)
        + ' · ' + ack.latency_ms.toFixed(0) + ' ms · ' + fps + ' FPS · ' + ack.name + ' (' + ack.device + ')';
    } else {
      state.status.textContent = 'Prüfung beschäftigt; das nächste aktuelle Frame wird verwendet.';
    }
  }
  return () => {
    state.disposed = true;
    state.halt('Kamera ist gestoppt.', false);
    document.removeEventListener('visibilitychange', state.onHidden);
    window.removeEventListener('offline', state.onOffline);
    window.removeEventListener('pagehide', state.onPageHide);
    state.start.onclick = state.stop.onclick = state.pause.onclick = state.resume.onclick = null;
    delete parentElement.__visionCamera;
  };
}
