// Adds a "Download video" button to every mounted scene. Rendering happens on the server
// (POST /api/scenes/export, poll, download); this file only starts the job and shows progress.
import './engine.js';

const ICON = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 20h14v-2H5v2zM12 4v9.2l3.6-3.6L17 11l-5 5-5-5 1.4-1.4L11 13.2V4h1z"/></svg>';

function addButton(player) {
  const transport = player.container.querySelector('.ek-transport');
  if (!transport || transport.querySelector('[data-act=export]') || !player.spec.steps.length) return;   // nothing timed, nothing to film
  const button = document.createElement('button');
  button.type = 'button';
  button.className = 'ek-btn';
  button.dataset.act = 'export';
  button.title = 'Download as MP4 video';
  button.setAttribute('aria-label', 'Download as video');
  button.innerHTML = ICON;
  transport.appendChild(button);
  button.addEventListener('click', () => exportVideo(player.spec, button));
}

async function exportVideo(spec, button) {
  if (!window.confirm('Exporting renders every frame on this machine, so it can take from under a minute to several minutes depending on your computer\'s specs (and the scene length). Keep this tab open. Continue?')) return;
  const idle = button.innerHTML;
  button.disabled = true;
  try {
    const start = await fetch('/api/scenes/export?fps=30&height=720&format=mp4', { method: 'POST', headers: { 'Content-Type': 'text/plain' }, body: JSON.stringify(spec) });
    const started = await start.json();
    if (!start.ok) throw new Error(started.error || 'export failed');
    for (;;) {
      await new Promise((r) => setTimeout(r, 700));
      const status = await (await fetch(`/api/scenes/export/${started.job}`)).json();
      if (status.state === 'failed') throw new Error(status.error);
      if (status.state === 'done') break;
      button.textContent = status.total ? `${Math.round(100 * status.done / status.total)}%` : '...';
    }
    const link = document.createElement('a');
    link.href = `/api/scenes/export/${started.job}/file`;
    link.click();
  } catch (e) {
    button.title = `Export failed: ${e.message}`;
    alert(`Could not export the video: ${e.message}`);
  } finally {
    button.disabled = false;
    button.innerHTML = idle;
  }
}

// mount() and mountRaw() return the player, hydrate() resolves to the list of players.
const { mount, mountRaw, hydrate } = window.EkScene;
window.EkScene.mount = (container, spec, opts) => { const p = mount(container, spec, opts); p.ready.then(() => addButton(p)); return p; };
window.EkScene.mountRaw = async (container, raw) => { const p = await mountRaw(container, raw); if (p) p.ready.then(() => addButton(p)); return p; };
window.EkScene.hydrate = async (root) => { const players = await hydrate(root); players.forEach((p) => p && p.ready.then(() => addButton(p))); return players; };
