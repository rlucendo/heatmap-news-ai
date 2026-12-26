// The About page is plain HTML. This fills in what comes from the config: the list of
// sources, and the contact form once there is one.

import { $, el, getJSON, isWebUrl } from "./dom.js";

const link = (href, text) => el("a", { href, target: "_blank", rel: "noopener noreferrer" }, text);

const { contact_form_url: form, sources } = await getJSON("data/site.json");
// The list pushes down what comes after it, and an address can lead there (#removal).
const target = document.getElementById(location.hash.slice(1));
const inView = target && Math.abs(target.getBoundingClientRect().top) < innerHeight;
$("source-list").replaceChildren(
  ...sources.map((s) => el("li", {}, isWebUrl(s.url) ? link(s.url, s.name) : s.name))
);
if (inView) target.scrollIntoView();
if (form.startsWith("https://")) {
  $("contact").replaceChildren(link(form, "Send a removal request"), ". The form opens in another site.");
}
