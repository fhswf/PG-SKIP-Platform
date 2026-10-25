export default function ({ parentElement, data, setTriggerValue }) {
  const canvas = parentElement.querySelector('canvas');
  const context = canvas.getContext('2d');
  const drawButton = parentElement.querySelector('[data-tool="draw"]');
  const selectButton = parentElement.querySelector('[data-tool="select"]');
  const deleteButton = parentElement.querySelector('[data-tool="delete"]');
  const status = parentElement.querySelector('[role="status"]');
  let boxes = data.boxes.map(box => ({ ...box }));
  let selected = Number(canvas.dataset.selected ?? -1);
  if (selected >= boxes.length) selected = -1;
  let mode = canvas.dataset.mode ?? 'draw';
  let gesture = null;
  let pending = false;
  let disposed = false;
  const bitmap = new Image();
  const clamp = value => Math.max(0, Math.min(1, value));
  const position = event => {
    const rect = canvas.getBoundingClientRect();
    return {x: clamp((event.clientX - rect.left) / rect.width), y: clamp((event.clientY - rect.top) / rect.height)};
  };
  const paint = () => {
    if (disposed || !bitmap.complete || !bitmap.naturalWidth) return;
    const width = canvas.width, height = canvas.height;
    context.clearRect(0, 0, width, height);
    context.drawImage(bitmap, 0, 0, width, height);
    const factor = width / Math.max(1, canvas.getBoundingClientRect().width);
    boxes.forEach((box, index) => {
      const x = box.x_min * width, y = box.y_min * height;
      const w = (box.x_max - box.x_min) * width, h = (box.y_max - box.y_min) * height;
      context.strokeStyle = index === selected ? '#ffbc42' : '#ff4058';
      context.fillStyle = index === selected ? '#ffbc4233' : '#ff405822';
      context.lineWidth = 2 * factor;
      context.fillRect(x, y, w, h); context.strokeRect(x, y, w, h);
      context.font = `${13 * factor}px sans-serif`;
      context.fillStyle = '#141b25';
      context.fillRect(x, Math.max(0, y - 19 * factor), 95 * factor, 19 * factor);
      context.fillStyle = '#ffffff';
      context.fillText(`Fehlerbereich ${index + 1}`, x + 3 * factor, Math.max(14 * factor, y - 4 * factor));
      if (index === selected) {
        context.fillStyle = '#ffbc42';
        for (const px of [x, x + w]) for (const py of [y, y + h]) context.fillRect(px - 4 * factor, py - 4 * factor, 8 * factor, 8 * factor);
      }
    });
    canvas.dataset.selected = String(selected);
    canvas.dataset.mode = mode;
    drawButton.setAttribute('aria-pressed', String(mode === 'draw'));
    selectButton.setAttribute('aria-pressed', String(mode === 'select'));
    deleteButton.disabled = selected < 0 || pending;
    status.textContent = pending ? 'Änderung wird gespeichert …' : `${boxes.length} Fehlerbereiche · ${mode === 'draw' ? 'Zum Zeichnen ziehen' : 'Box auswählen; ziehen zum Verschieben, Ecken zum Skalieren'}`;
  };
  const commit = () => {
    pending = true;
    paint();
    setTriggerValue('changed', {image_id: data.image_id, revision: data.revision, boxes});
  };
  const chooseMode = next => { if (pending) return; mode = next; paint(); };
  drawButton.onclick = () => chooseMode('draw');
  selectButton.onclick = () => chooseMode('select');
  const remove = () => {
    if (selected < 0 || pending) return;
    boxes.splice(selected, 1); selected = -1; commit();
  };
  deleteButton.onclick = remove;
  canvas.onkeydown = event => {
    if (event.key === 'Delete' || event.key === 'Backspace') { event.preventDefault(); remove(); }
    if (event.key === 'Escape' && gesture) {
      boxes = gesture.before; selected = Math.min(selected, boxes.length - 1); gesture = null; paint();
    }
  };
  canvas.onpointerdown = event => {
    if (pending || event.button !== 0) return;
    canvas.focus();
    const point = position(event);
    const before = boxes.map(box => ({...box}));
    if (mode === 'draw') {
      if (boxes.length >= data.max_boxes) { status.textContent = 'Maximale Anzahl Fehlerbereiche erreicht.'; return; }
      selected = boxes.length;
      boxes.push({x_min: point.x, y_min: point.y, x_max: point.x, y_max: point.y});
      gesture = {kind: 'draw', start: point, before};
    } else {
      let corner = null;
      const rect = canvas.getBoundingClientRect();
      if (selected >= 0) {
        const box = boxes[selected];
        for (const x of ['x_min', 'x_max']) for (const y of ['y_min', 'y_max']) {
          if (Math.abs(point.x - box[x]) * rect.width < 10 && Math.abs(point.y - box[y]) * rect.height < 10) corner = {x, y};
        }
      }
      if (corner) gesture = {kind: 'resize', start: point, before, corner, initial: {...boxes[selected]}};
      else {
        selected = boxes.findLastIndex(box => point.x >= box.x_min && point.x <= box.x_max && point.y >= box.y_min && point.y <= box.y_max);
        if (selected >= 0) gesture = {kind: 'move', start: point, before, initial: {...boxes[selected]}};
      }
    }
    if (gesture) canvas.setPointerCapture(event.pointerId);
    paint();
  };
  canvas.onpointermove = event => {
    if (!gesture || pending) return;
    const point = position(event), box = boxes[selected];
    if (gesture.kind === 'draw') {
      box.x_min = Math.min(point.x, gesture.start.x); box.x_max = Math.max(point.x, gesture.start.x);
      box.y_min = Math.min(point.y, gesture.start.y); box.y_max = Math.max(point.y, gesture.start.y);
    } else if (gesture.kind === 'move') {
      const old = gesture.initial;
      const dx = Math.max(-old.x_min, Math.min(1 - old.x_max, point.x - gesture.start.x));
      const dy = Math.max(-old.y_min, Math.min(1 - old.y_max, point.y - gesture.start.y));
      Object.assign(box, {x_min: old.x_min + dx, x_max: old.x_max + dx, y_min: old.y_min + dy, y_max: old.y_max + dy});
    } else {
      const corner = gesture.corner, epsilonX = 1 / data.original_width, epsilonY = 1 / data.original_height;
      box[corner.x] = corner.x === 'x_min' ? Math.min(point.x, box.x_max - epsilonX) : Math.max(point.x, box.x_min + epsilonX);
      box[corner.y] = corner.y === 'y_min' ? Math.min(point.y, box.y_max - epsilonY) : Math.max(point.y, box.y_min + epsilonY);
    }
    paint();
  };
  canvas.onpointerup = event => {
    if (!gesture) return;
    const before = gesture.before;
    const box = boxes[selected];
    gesture = null;
    if (canvas.hasPointerCapture(event.pointerId)) canvas.releasePointerCapture(event.pointerId);
    if ((box.x_max - box.x_min) * data.original_width < 1 || (box.y_max - box.y_min) * data.original_height < 1) {
      boxes = before; selected = Math.min(selected, boxes.length - 1); paint(); return;
    }
    if (JSON.stringify(before) !== JSON.stringify(boxes)) commit();
    else paint();
  };
  canvas.onpointercancel = () => {
    if (gesture) { boxes = gesture.before; selected = Math.min(selected, boxes.length - 1); gesture = null; paint(); }
  };
  const observer = new ResizeObserver(paint);
  observer.observe(canvas);
  bitmap.onload = () => { if (disposed) return; canvas.width = bitmap.naturalWidth; canvas.height = bitmap.naturalHeight; paint(); };
  bitmap.onerror = () => { status.textContent = 'Bildvorschau konnte nicht geladen werden.'; };
  bitmap.src = data.image;
  return () => {
    disposed = true;
    observer.disconnect();
    canvas.onpointerdown = canvas.onpointermove = canvas.onpointerup = canvas.onpointercancel = canvas.onkeydown = null;
    drawButton.onclick = selectButton.onclick = deleteButton.onclick = null;
    bitmap.onload = bitmap.onerror = null;
  };
}