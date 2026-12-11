/**
 * Minimal observable pub-sub store for KalaSaarthi frontend state.
 * @template T
 */
export class Store {
  /**
   * @param {T} initialState
   */
  constructor(initialState) {
    /** @type {T} */
    this._state = structuredClone(initialState);
    /** @type {Set<(state: T) => void>} */
    this._listeners = new Set();
  }

  /**
   * Return a snapshot of current state.
   * @returns {T}
   */
  getState() {
    return this._state;
  }

  /**
   * Merge partial updates or apply an updater function and notify subscribers.
   * @param {Partial<T> | ((prev: T) => T)} updater
   */
  setState(updater) {
    const next =
      typeof updater === "function" ? updater(this._state) : { ...this._state, ...updater };
    this._state = next;
    for (const listener of this._listeners) {
      listener(this._state);
    }
  }

  /**
   * Subscribe to state changes.
   * @param {(state: T) => void} listener
   * @returns {() => void}
   */
  subscribe(listener) {
    this._listeners.add(listener);
    return () => {
      this._listeners.delete(listener);
    };
  }
}
