// Web-preview stand-in for expo-secure-store: same async API over
// localStorage, so login survives a reload in the browser preview.
function read(key) {
  try {
    return localStorage.getItem(key);
  } catch {
    return null;
  }
}
module.exports = {
  getItemAsync: async (key) => read(key),
  setItemAsync: async (key, value) => {
    try {
      localStorage.setItem(key, value);
    } catch {}
  },
  deleteItemAsync: async (key) => {
    try {
      localStorage.removeItem(key);
    } catch {}
  },
};
