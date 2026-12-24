import { el } from './dom.js';
import { showHome } from './home.js';
import { showProject } from './project.js';

const app = document.getElementById('app');
const match = /^\/project\/([^/]+)\/?$/.exec(location.pathname);

(match ? showProject(app, decodeURIComponent(match[1])) : showHome(app)).catch((error) => {
  app.replaceChildren(
    el('main', { class: 'boot' },
      el('h1', {}, 'This could not be opened'),
      el('p', {}, error.message),
      el('a', { class: 'btn', href: '/' }, 'All projects'))
  );
});
