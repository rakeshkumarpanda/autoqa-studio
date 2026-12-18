import { ui } from '../actions/ui-actions';

/**
 * Example component object for a part that appears on many pages, such as the top menu.
 * Pages use components, so the same selectors are never written twice.
 */
export class HeaderComponent {
  readonly root = 'header, [role="banner"], nav';

  openMenu(linkText: string) {
    return cy.get(this.root).first().contains('a', linkText).click();
  }

  isShown() {
    return ui.count(this.root);
  }
}
