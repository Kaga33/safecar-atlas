/**
 * Minimal zero-dependency in-memory DOM harness for mounting real React 19 components
 * (via react-dom/client createRoot + React.act) inside Vitest node environment.
 * Supports real useState/useEffect/useRef, React key remounting, click/change/input events,
 * input/select/textarea value bindings, and file inputs without adding any npm packages.
 */

type ListenerEntry = {
  listener: EventListenerOrEventListenerObject;
  capture: boolean;
};

export class FakeEvent {
  type: string;
  bubbles: boolean;
  cancelable: boolean;
  defaultPrevented = false;
  target: FakeNode | null = null;
  currentTarget: FakeNode | null = null;
  eventPhase = 0;
  timeStamp = Date.now();
  isTrusted = true;
  private _stopped = false;
  private _immediateStopped = false;

  constructor(type: string, init?: { bubbles?: boolean; cancelable?: boolean }) {
    this.type = type;
    this.bubbles = init?.bubbles ?? false;
    this.cancelable = init?.cancelable ?? false;
  }

  preventDefault(): void {
    if (this.cancelable) this.defaultPrevented = true;
  }
  stopPropagation(): void {
    this._stopped = true;
  }
  stopImmediatePropagation(): void {
    this._stopped = true;
    this._immediateStopped = true;
  }
  get _isStopped(): boolean {
    return this._stopped;
  }
  get _isImmediateStopped(): boolean {
    return this._immediateStopped;
  }
}

export class FakeNode {
  nodeType: number;
  nodeName: string;
  parentNode: FakeNode | null = null;
  childNodes: FakeNode[] = [];
  ownerDocument: FakeDocument | null = null;
  private _listeners = new Map<string, ListenerEntry[]>();

  constructor(nodeType: number, nodeName: string, ownerDocument: FakeDocument | null) {
    this.nodeType = nodeType;
    this.nodeName = nodeName;
    this.ownerDocument = ownerDocument;
  }

  get firstChild(): FakeNode | null {
    return this.childNodes[0] ?? null;
  }
  get lastChild(): FakeNode | null {
    return this.childNodes[this.childNodes.length - 1] ?? null;
  }
  get nextSibling(): FakeNode | null {
    if (!this.parentNode) return null;
    const idx = this.parentNode.childNodes.indexOf(this);
    return idx >= 0 ? (this.parentNode.childNodes[idx + 1] ?? null) : null;
  }
  get previousSibling(): FakeNode | null {
    if (!this.parentNode) return null;
    const idx = this.parentNode.childNodes.indexOf(this);
    return idx > 0 ? (this.parentNode.childNodes[idx - 1] ?? null) : null;
  }
  get parentElement(): FakeElement | null {
    return this.parentNode instanceof FakeElement ? this.parentNode : null;
  }

  appendChild<T extends FakeNode>(child: T): T {
    if (child.parentNode) {
      child.parentNode.removeChild(child);
    }
    child.parentNode = this;
    this.childNodes.push(child);
    return child;
  }

  insertBefore<T extends FakeNode>(child: T, refNode: FakeNode | null): T {
    if (!refNode) return this.appendChild(child);
    if (child.parentNode) {
      child.parentNode.removeChild(child);
    }
    const idx = this.childNodes.indexOf(refNode);
    child.parentNode = this;
    if (idx < 0) {
      this.childNodes.push(child);
    } else {
      this.childNodes.splice(idx, 0, child);
    }
    return child;
  }

  removeChild<T extends FakeNode>(child: T): T {
    const idx = this.childNodes.indexOf(child);
    if (idx >= 0) {
      this.childNodes.splice(idx, 1);
      child.parentNode = null;
    }
    return child;
  }

  contains(other: FakeNode | null): boolean {
    let cur: FakeNode | null = other;
    while (cur) {
      if (cur === this) return true;
      cur = cur.parentNode;
    }
    return false;
  }

  addEventListener(
    type: string,
    listener: EventListenerOrEventListenerObject | null,
    options?: boolean | AddEventListenerOptions,
  ): void {
    if (!listener) return;
    const capture = typeof options === 'boolean' ? options : Boolean(options?.capture);
    const list = this._listeners.get(type) ?? [];
    if (!list.some((e) => e.listener === listener && e.capture === capture)) {
      list.push({ listener, capture });
      this._listeners.set(type, list);
    }
  }

  removeEventListener(
    type: string,
    listener: EventListenerOrEventListenerObject | null,
    options?: boolean | EventListenerOptions,
  ): void {
    if (!listener) return;
    const capture = typeof options === 'boolean' ? options : Boolean(options?.capture);
    const list = this._listeners.get(type);
    if (!list) return;
    this._listeners.set(
      type,
      list.filter((e) => !(e.listener === listener && e.capture === capture)),
    );
  }

  _invokeListeners(event: FakeEvent, capture: boolean): void {
    const list = [...(this._listeners.get(event.type) ?? [])];
    for (const entry of list) {
      if (entry.capture !== capture) continue;
      if (event._isImmediateStopped) break;
      event.currentTarget = this;
      if (typeof entry.listener === 'function') {
        entry.listener.call(this, event as unknown as Event);
      } else {
        entry.listener.handleEvent(event as unknown as Event);
      }
    }
  }

  dispatchEvent(event: FakeEvent): boolean {
    event.target = this;
    const path: FakeNode[] = [];
    let cur: FakeNode | null = this;
    while (cur) {
      path.unshift(cur);
      cur = cur.parentNode;
    }
    // Capture phase
    event.eventPhase = 1;
    for (let i = 0; i < path.length - 1; i++) {
      if (event._isStopped) break;
      path[i]._invokeListeners(event, true);
    }
    // Target phase
    if (!event._isStopped) {
      event.eventPhase = 2;
      this._invokeListeners(event, true);
      if (!event._isStopped) {
        this._invokeListeners(event, false);
      }
    }
    // Bubble phase
    if (event.bubbles && !event._isStopped) {
      event.eventPhase = 3;
      for (let i = path.length - 2; i >= 0; i--) {
        if (event._isStopped) break;
        path[i]._invokeListeners(event, false);
      }
    }
    return !event.defaultPrevented;
  }

  get textContent(): string {
    return this.childNodes.map((c) => c.textContent).join('');
  }

  set textContent(val: string) {
    for (const c of [...this.childNodes]) {
      this.removeChild(c);
    }
    if (val) {
      this.appendChild(new FakeText(val, this.ownerDocument));
    }
  }
}

export class FakeText extends FakeNode {
  data: string;
  constructor(data: string, ownerDocument: FakeDocument | null) {
    super(3, '#text', ownerDocument);
    this.data = data;
  }
  get nodeValue(): string {
    return this.data;
  }
  set nodeValue(v: string) {
    this.data = v;
  }
  get textContent(): string {
    return this.data;
  }
  set textContent(v: string) {
    this.data = v;
  }
}

export class FakeComment extends FakeNode {
  data: string;
  constructor(data: string, ownerDocument: FakeDocument | null) {
    super(8, '#comment', ownerDocument);
    this.data = data;
  }
  get textContent(): string {
    return '';
  }
}

export class FakeElement extends FakeNode {
  tagName: string;
  namespaceURI = 'http://www.w3.org/1999/xhtml';
  attributes = new Map<string, string>();
  style: Record<string, string> = {};
  oninput: unknown = null;
  onchange: unknown = null;
  onclick: unknown = null;
  onfocus: unknown = null;
  onblur: unknown = null;
  disabled = false;
  checked = false;
  defaultChecked = false;
  defaultValue = '';
  selected = false;
  multiple = false;
  files: File[] | null = null;
  private _value = '';

  constructor(tagName: string, ownerDocument: FakeDocument | null) {
    super(1, tagName.toUpperCase(), ownerDocument);
    this.tagName = tagName.toUpperCase();
  }

  get value(): string {
    if (this.tagName === 'OPTION' && !this._value && !this.attributes.has('value')) {
      return this.textContent;
    }
    if (this.tagName === 'SELECT') {
      const sel = this.options.find((o) => o.selected);
      return sel ? sel.value : (this._value || (this.options[0]?.value ?? ''));
    }
    return this._value;
  }

  set value(v: string) {
    this._value = v == null ? '' : String(v);
    if (this.tagName === 'SELECT') {
      for (const opt of this.options) {
        opt.selected = opt.value === this._value;
      }
    }
  }

  get type(): string {
    return this.attributes.get('type') ?? (this.tagName === 'SELECT' ? 'select-one' : 'text');
  }

  set type(v: string) {
    this.attributes.set('type', String(v));
  }

  get className(): string {
    return this.attributes.get('class') ?? '';
  }

  set className(v: string) {
    this.attributes.set('class', v);
  }

  get id(): string {
    return this.attributes.get('id') ?? '';
  }

  set id(v: string) {
    this.attributes.set('id', v);
  }

  get options(): FakeElement[] {
    return this.querySelectorAll('option');
  }

  get selectedIndex(): number {
    const opts = this.options;
    const idx = opts.findIndex((o) => o.selected || o.value === this._value);
    return idx;
  }

  get children(): FakeElement[] {
    return this.childNodes.filter((n): n is FakeElement => n instanceof FakeElement);
  }

  setAttribute(name: string, value: string): void {
    const str = String(value);
    this.attributes.set(name, str);
    if (name === 'value') this._value = str;
    if (name === 'disabled') this.disabled = true;
    if (name === 'checked') this.checked = true;
  }

  getAttribute(name: string): string | null {
    return this.attributes.get(name) ?? null;
  }

  removeAttribute(name: string): void {
    this.attributes.delete(name);
    if (name === 'disabled') this.disabled = false;
    if (name === 'checked') this.checked = false;
  }

  hasAttribute(name: string): boolean {
    return this.attributes.has(name);
  }

  focus(): void {
    if (this.ownerDocument) {
      this.ownerDocument.activeElement = this;
    }
  }

  blur(): void {
    if (this.ownerDocument && this.ownerDocument.activeElement === this) {
      this.ownerDocument.activeElement = this.ownerDocument.body;
    }
  }

  get innerHTML(): string {
    return this.textContent;
  }

  set innerHTML(val: string) {
    this.textContent = val;
  }

  private _matchesSimple(selector: string): boolean {
    const s = selector.trim();
    const attrMatch = s.match(/^([a-z0-9_-]*)\[([a-zA-Z0-9_-]+)="([^"]+)"\]$/);
    if (attrMatch) {
      const [, tag, attr, val] = attrMatch;
      if (tag && this.tagName !== tag.toUpperCase()) return false;
      return this.attributes.get(attr) === val;
    }
    if (s.startsWith('#')) return this.id === s.slice(1);
    return this.tagName === s.toUpperCase();
  }

  querySelectorAll(selector: string): FakeElement[] {
    const out: FakeElement[] = [];
    const walk = (node: FakeNode) => {
      for (const child of node.childNodes) {
        if (child instanceof FakeElement) {
          if (child._matchesSimple(selector)) out.push(child);
          walk(child);
        }
      }
    };
    walk(this);
    return out;
  }

  querySelector(selector: string): FakeElement | null {
    return this.querySelectorAll(selector)[0] ?? null;
  }
}

export class FakeDocument extends FakeNode {
  documentElement: FakeElement;
  head: FakeElement;
  body: FakeElement;
  activeElement: FakeElement | null = null;
  defaultView: unknown;
  oninput: unknown = null;
  onchange: unknown = null;
  onclick: unknown = null;

  constructor(defaultView: unknown) {
    super(9, '#document', null);
    this.ownerDocument = this;
    this.defaultView = defaultView;
    this.documentElement = new FakeElement('html', this);
    this.head = new FakeElement('head', this);
    this.body = new FakeElement('body', this);
    this.appendChild(this.documentElement);
    this.documentElement.appendChild(this.head);
    this.documentElement.appendChild(this.body);
  }

  createElement(tag: string): FakeElement {
    return new FakeElement(tag, this);
  }

  createElementNS(_ns: string, tag: string): FakeElement {
    return new FakeElement(tag, this);
  }

  createTextNode(text: string): FakeText {
    return new FakeText(text, this);
  }

  createComment(text: string): FakeComment {
    return new FakeComment(text, this);
  }

  querySelector(selector: string): FakeElement | null {
    return this.body.querySelector(selector);
  }

  querySelectorAll(selector: string): FakeElement[] {
    return this.body.querySelectorAll(selector);
  }
}

export interface InstalledFakeDom {
  document: FakeDocument;
  container: FakeElement;
  cleanup: () => void;
}

export function installFakeDom(): InstalledFakeDom {
  const prev = {
    window: (globalThis as Record<string, unknown>).window,
    document: (globalThis as Record<string, unknown>).document,
    HTMLElement: (globalThis as Record<string, unknown>).HTMLElement,
    Element: (globalThis as Record<string, unknown>).Element,
    Node: (globalThis as Record<string, unknown>).Node,
    Event: (globalThis as Record<string, unknown>).Event,
    HTMLInputElement: (globalThis as Record<string, unknown>).HTMLInputElement,
    HTMLTextAreaElement: (globalThis as Record<string, unknown>).HTMLTextAreaElement,
    HTMLSelectElement: (globalThis as Record<string, unknown>).HTMLSelectElement,
    HTMLIFrameElement: (globalThis as Record<string, unknown>).HTMLIFrameElement,
    IS_REACT_ACT_ENVIRONMENT: (globalThis as Record<string, unknown>).IS_REACT_ACT_ENVIRONMENT,
  };

  const fakeWin: Record<string, unknown> = {
    addEventListener: () => {},
    removeEventListener: () => {},
    location: { pathname: '/workbench', search: '', origin: 'http://127.0.0.1:5173' },
    history: { pushState: () => {}, replaceState: () => {} },
    Event: FakeEvent,
    HTMLElement: FakeElement,
    Element: FakeElement,
    Node: FakeNode,
    HTMLInputElement: FakeElement,
    HTMLTextAreaElement: FakeElement,
    HTMLSelectElement: FakeElement,
    HTMLIFrameElement: FakeElement,
  };
  const doc = new FakeDocument(fakeWin);
  fakeWin.document = doc;
  const container = doc.createElement('div');
  doc.body.appendChild(container);

  const g = globalThis as Record<string, unknown>;
  g.window = fakeWin;
  g.document = doc;
  g.HTMLElement = FakeElement;
  g.Element = FakeElement;
  g.Node = FakeNode;
  g.Event = FakeEvent;
  g.HTMLInputElement = FakeElement;
  g.HTMLTextAreaElement = FakeElement;
  g.HTMLSelectElement = FakeElement;
  g.HTMLIFrameElement = FakeElement;
  g.IS_REACT_ACT_ENVIRONMENT = true;

  return {
    document: doc,
    container,
    cleanup: () => {
      for (const [k, v] of Object.entries(prev)) {
        if (v === undefined) delete g[k];
        else g[k] = v;
      }
    },
  };
}

const protoValueSetter = Object.getOwnPropertyDescriptor(FakeElement.prototype, 'value')?.set;

export function setInputValue(el: FakeElement, nextValue: string): void {
  if (el.disabled) return;
  if (protoValueSetter) {
    protoValueSetter.call(el, nextValue);
  } else {
    el.value = nextValue;
  }
  el.dispatchEvent(new FakeEvent('input', { bubbles: true, cancelable: true }));
  el.dispatchEvent(new FakeEvent('change', { bubbles: true, cancelable: true }));
}

export function setSelectValue(el: FakeElement, nextValue: string): void {
  if (el.disabled) return;
  if (protoValueSetter) {
    protoValueSetter.call(el, nextValue);
  } else {
    el.value = nextValue;
  }
  el.dispatchEvent(new FakeEvent('change', { bubbles: true, cancelable: true }));
}

export function setFileInput(el: FakeElement, files: File[]): void {
  if (el.disabled) return;
  el.files = files;
  el.dispatchEvent(new FakeEvent('change', { bubbles: true, cancelable: true }));
}

export function clickElement(el: FakeElement): void {
  if (el.disabled) return;
  el.dispatchEvent(new FakeEvent('click', { bubbles: true, cancelable: true }));
}
