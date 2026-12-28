// The trip on this device, so it survives a reload and can continue in the next call.
const KEY = "sahayak.trip.v5"; // change the number whenever the card's shape changes

export function load() {
  try {
    return JSON.parse(localStorage.getItem(KEY));
  } catch {
    return null; // storage blocked: the trip just lasts until reload
  }
}

export function save(trip) {
  try {
    if (trip) localStorage.setItem(KEY, JSON.stringify(trip));
    else localStorage.removeItem(KEY);
  } catch { /* same as above */ }
}
