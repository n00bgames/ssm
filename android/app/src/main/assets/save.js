// WebView has no built-in consumer for blob downloads. Transfer one chunk per
// acknowledgement through a channel delivered to the SSM main frame only.
(() => {
  const receive = event => {
    if (event.data !== 'ssm-save' || !event.ports.length) return;
    window.removeEventListener('message', receive);
    const port = event.ports[0];
    let pending = null;
    async function offer(file, name) {
      if (pending) return port.postMessage('busy');
      const entry = pending = {offset: 0};
      try {
        if (typeof file === 'string') {
          const response = await fetch(file, {mode:'same-origin', redirect:'error'});
          if (!response.ok) throw Error();
          const disposition = response.headers.get('Content-Disposition') || '';
          name = disposition.match(/filename="([^"]+)"/i)?.[1];
          if (!name || !/attachment/i.test(disposition)) throw Error();
          file = await response.blob();
        }
        if (!(file instanceof Blob) || !name) throw Error();
        entry.file = file;
        port.postMessage('save:' + name);
      } catch { port.postMessage('error'); }
    }
    port.onmessage = ({data}) => {
      if (data === 'cancel' || data === 'saved') { pending = null; return; }
      if (data.startsWith('fetch:')) return offer(data.slice(6));
      if (data !== 'next' || !pending?.file) return;
      const entry = pending;
      if (entry.offset >= entry.file.size) return port.postMessage('done');
      const chunk = entry.file.slice(entry.offset, entry.offset + 65536);
      entry.offset += chunk.size;
      const reader = new FileReader();
      reader.onload = () => {
        if (entry === pending) port.postMessage('data:' + reader.result.split(',')[1]);
      };
      reader.onerror = () => port.postMessage('error');
      reader.readAsDataURL(chunk);
    };
    // Accept a Blob directly, before the browser creates a temporary object URL.
    window.ssmAndroidSave = (file, name) => {
      if (file instanceof Blob) return offer(file, name);
    };
  };
  window.addEventListener('message', receive);
})();
