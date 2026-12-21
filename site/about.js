// The About page is plain HTML. This only swaps the contact link for the form, once there is one.

import { $, el, getJSON } from "./dom.js";

const { contact_form_url: form } = await getJSON("data/site.json");
if (form.startsWith("https://")) {
  $("contact").replaceChildren(
    el("a", { href: form, target: "_blank", rel: "noopener noreferrer" }, "Send a removal request"),
    ". The form opens in another site."
  );
}
