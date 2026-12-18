/**
 * Common browser actions for Cypress, in one place.
 * Cypress retries commands until they pass, so these helpers add no fixed waits.
 * Each helper logs a readable step in the Cypress command log.
 */
type Target = string;

function step(message: string): void {
  Cypress.log({ name: 'step', message });
}

export const ui = {
  // Navigation
  open(path: string) { step(`Open ${path || 'start page'}`); return cy.visit(path || String(Cypress.config('baseUrl') || '/')); },
  reload() { return cy.reload(); },
  goBack() { return cy.go('back'); },
  urlShouldContain(part: string) { return cy.location('href').should('contain', part); },

  // Mouse and keyboard
  click(target: Target) { step(`Click ${target}`); return cy.get(target).should('be.visible').click(); },
  clickText(text: string | RegExp) { step(`Click "${text}"`); return cy.contains(text).should('be.visible').click(); },
  doubleClick(target: Target) { return cy.get(target).should('be.visible').dblclick(); },
  rightClick(target: Target) { return cy.get(target).should('be.visible').rightclick(); },
  hover(target: Target) { return cy.get(target).trigger('mouseover').trigger('mouseenter'); },
  press(key: string) { return cy.get('body').type(`{${key}}`); },
  scrollIntoView(target: Target) { return cy.get(target).scrollIntoView(); },
  dragAndDrop(source: Target, destination: Target) {
    const data = new DataTransfer();
    cy.get(source).trigger('dragstart', { dataTransfer: data });
    return cy.get(destination).trigger('drop', { dataTransfer: data }).trigger('dragend', { dataTransfer: data });
  },

  // Forms
  type(target: Target, text: string, options: { secret?: boolean } = {}) {
    step(`Type into ${target}`);
    return cy.get(target).should('be.visible').clear().type(text, { log: !options.secret, delay: 0 });
  },
  clear(target: Target) { return cy.get(target).clear(); },
  selectByText(target: Target, text: string) { return cy.get(target).select(text); },
  check(target: Target) { return cy.get(target).check(); },
  uncheck(target: Target) { return cy.get(target).uncheck(); },
  uploadFile(target: Target, file: string) { step(`Upload ${file}`); return cy.get(target).selectFile(file, { force: true }); },

  // Reading
  text(target: Target) { return cy.get(target).invoke('text').then((t) => String(t).trim()); },
  value(target: Target) { return cy.get(target).invoke('val'); },
  count(target: Target) { return cy.get(target).its('length'); },

  /** Reads an HTML table as a list of rows keyed by column header. */
  readTable(target: Target) {
    return cy.get(target).then(($table) => {
      const table = $table[0];
      const headers = Array.from(table.querySelectorAll('thead th, tr:first-child th')).map((h) => (h.textContent || '').trim());
      return Array.from(table.querySelectorAll('tbody tr')).map((row) => {
        const cells = Array.from(row.querySelectorAll('td')).map((c) => (c.textContent || '').trim());
        return Object.fromEntries(cells.map((c, i) => [headers[i] || `column${i + 1}`, c]));
      });
    });
  },

  // Frames, tabs and dialogs
  /** The body of an iframe, ready for cy commands: ui.frameBody('#payment').find('input').type('...'). */
  frameBody(target: Target) {
    return cy.get(target).its('0.contentDocument.body').should('not.be.empty').then((body) => cy.wrap(body));
  },
  /** Cypress uses one tab. Links that open a new tab are opened in the same tab instead. */
  openLinkInSameTab(target: Target) { return cy.get(target).invoke('removeAttr', 'target').click(); },
  acceptNextConfirm() { cy.once('window:confirm', () => true); },
  dismissNextConfirm() { cy.once('window:confirm', () => false); },
  answerNextPrompt(text: string) { cy.window().then((win) => { cy.stub(win, 'prompt').returns(text); }); },

  // Network
  /** Name a request before the action, then wait for it: ui.watchRequest('GET', '**\/api/cart', 'cart') ... cy.wait('@cart'). */
  watchRequest(method: string, url: string, alias: string) { return cy.intercept(method, url).as(alias); },

  // Browser state
  setCookie(name: string, value: string) { return cy.setCookie(name, value); },
  cookie(name: string) { return cy.getCookie(name); },
  clearCookies() { return cy.clearCookies(); },
  localStorageItem(key: string) { return cy.window().then((win) => win.localStorage.getItem(key)); },
  screenshot(name: string) { return cy.screenshot(name, { capture: 'fullPage' }); },
};
