import { create } from "zustand";

/**
 * The text in the app's search box. It lives outside any one screen: the
 * box sits in the top bar on every page, and the Transactions list is
 * what it filters, so typing on one page and landing on the other must
 * show the same words.
 */
interface SearchState {
  query: string;
  setQuery: (query: string) => void;
}

export const useSearchStore = create<SearchState>((set) => ({
  query: "",
  setQuery: (query) => set({ query }),
}));
