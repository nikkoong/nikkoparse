/** Talking to the server on this computer. */

async function call(method, path, body) {
  const options = { method, headers: { 'X-NikkoParse': '1' } };
  if (body instanceof FormData) options.body = body;
  else if (body !== undefined) {
    options.headers['Content-Type'] = 'application/json';
    options.body = JSON.stringify(body);
  }
  let response;
  try {
    response = await fetch(`/api${path}`, options);
  } catch {
    throw new Error('nikkoParse is not running. Start it again from the terminal, then reload.');
  }
  const type = response.headers.get('Content-Type') || '';
  const data = type.includes('json') ? await response.json() : await response.text();
  if (!response.ok) throw new Error(data.error || 'Something went wrong.');
  return data;
}

const enc = encodeURIComponent;
const project = (id) => `/projects/${enc(id)}`;
const cell = (id, field, file) => `${project(id)}/results/${enc(field)}/${enc(file)}`;

export const api = {
  status: () => call('GET', '/status'),
  projects: () => call('GET', '/projects'),
  createProject: (name) => call('POST', '/projects', { name }),
  createSample: () => call('POST', '/projects/sample', {}),
  project: (id) => call('GET', project(id)),
  changeProject: (id, change) => call('PATCH', project(id), change),
  deleteProject: (id) => call('DELETE', project(id)),

  addFile(id, file, password) {
    const form = new FormData();
    form.append('files', file);
    if (password) form.append('password', password);
    return call('POST', `${project(id)}/files`, form).then(([result]) => result);
  },
  removeFile: (id, file) => call('DELETE', `${project(id)}/files/${enc(file)}`),
  fileText: (id, file) => call('GET', `${project(id)}/files/${enc(file)}/text`).then((d) => d.text),

  filePages: (id, file) => call('GET', `${project(id)}/files/${enc(file)}/pages`),
  pageUrl: (id, file, page) => `/api${project(id)}/files/${enc(file)}/pages/${page}`,

  results: (id) => call('GET', `${project(id)}/results`),
  setValue: (id, field, file, value) => call('PUT', cell(id, field, file), { value }),
  clearValue: (id, field, file) => call('DELETE', cell(id, field, file)),
  setChecked: (id, field, filenames, checked) =>
    call('PUT', `${project(id)}/checked`, { field_id: field, filenames, checked }),
  renameLayout: (id, layout, name) => call('PATCH', `${project(id)}/layouts/${enc(layout)}`, { name }),
  mergeLayout: (id, layout, into) => call('POST', `${project(id)}/layouts/${enc(layout)}/merge`, { into }),
  moveFile: (id, file, layout) => call('PATCH', `${project(id)}/files/${enc(file)}/layout`, { layout }),
  exportUrl: (id, format, tidy) => `/api${project(id)}/export?format=${format}&tidy=${tidy ? 1 : 0}`,
  exportText: (id, format, tidy) => call('GET', `${project(id)}/export?format=${format}&tidy=${tidy ? 1 : 0}`),

  suggestions: (id) => call('GET', `${project(id)}/suggestions`),
  acceptFields: (id, fields, index) => call('POST', `${project(id)}/fields/accept`, { fields, index }),
  previewField: (id, pick) => call('POST', `${project(id)}/fields/preview`, pick),
  pickValue: (id, pick) => call('POST', `${project(id)}/fields`, pick),
  updateField: (id, field, change) => call('PATCH', `${project(id)}/fields/${enc(field)}`, change),
  deleteField: (id, field) => call('DELETE', `${project(id)}/fields/${enc(field)}`),
  tryPatterns: (id, patterns) => call('POST', `${project(id)}/patterns/try`, { regex_patterns: patterns }),
};
