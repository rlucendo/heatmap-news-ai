// The back button undoes the last thing the reader did on the page, before leaving it: it
// closes the story or brings back the earlier filters. On phones the story covers the page,
// so people expect to go back from it, and more so inside the browser of a chat app.

const storyIsOpen = () => Boolean(history.state?.story);

/** The reader opened a story. Another one takes its place, so one step back closes it. */
export function storyOpened(url) {
  history[storyIsOpen() ? "replaceState" : "pushState"]({ story: true }, "", url);
}

/** The reader closed it: the same as going back, unless the page was opened with the story. */
export function storyClosed(url) {
  if (storyIsOpen()) history.back();
  else history.replaceState(null, "", url);
}

/** The reader chose other filters, which also closes the story. */
export function filtersChanged(url) {
  history[storyIsOpen() ? "replaceState" : "pushState"](null, "", url);
}

/** `restore` gets the parameters of the address that the page goes back or forward to. */
export function onBack(restore) {
  addEventListener("popstate", () => restore(new URLSearchParams(location.search)));
}
