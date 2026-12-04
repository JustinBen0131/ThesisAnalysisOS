/* The proposal form on the collection page.
   The Send button is disabled in the markup. This script enables it only when the form's data-endpoint names an
   address on this same site. With no such address it says plainly that proposals are not open, sends nothing, and
   offers the visitor a copy of their own draft as a text file on their own device.
   Request:  POST application/json {name, email, link, note} (all strings; note may be empty). No cookies, no referrer.
             The one function "deliver" below holds the whole exchange, so the site can fit it to its service.
   Answer:   received only when the server answers 2xx with a JSON document whose "ok" is true and whose "receipt"
             is the short reference under which it stored the proposal. A web page, an empty answer, a status alone
             or any other document is treated as unconfirmed, and the visitor's entries stay in the form.
   The server stores the proposal privately, notifies the site owner by email, and a person replies to the proposer.
   Same-origin, no dependencies, no inline style. */
(() => {
  "use strict";
  const form = document.getElementById("propose");
  if (!form) return;
  const status = form.querySelector(".pub-propose-status"), button = form.querySelector("button[type=submit]");
  const draft = form.querySelector(".pub-propose-draft");
  const say = (text, bad) => { status.textContent = text; status.classList.toggle("is-bad", !!bad); };
  const value = name => (form.elements[name] ? String(form.elements[name].value || "").trim() : "");
  const entries = () => ({ name: value("name"), email: value("email"), link: value("link"), note: value("note") });
  const web = text => { try { const u = new URL(text); return u.protocol === "https:" || u.protocol === "http:"; } catch (error) { return false; } };
  form.addEventListener("input", () => { if (status.classList.contains("is-bad")) say(""); });

  /* the address to send to, or "" when none is configured on this same site */
  const endpoint = (() => {
    const raw = form.dataset.endpoint || "";
    if (!raw || !/^https?:$/.test(location.protocol)) return "";
    try { const u = new URL(raw, location.href); return u.origin === location.origin ? u.href : ""; } catch (error) { return ""; }
  })();

  /* sends one proposal and returns the server's reference for it; throws when the server did not store it */
  const deliver = async body => {
    const answer = await fetch(endpoint, { method: "POST", headers: { "Content-Type": "application/json", "Accept": "application/json" },
      body: JSON.stringify(body), credentials: "omit", referrerPolicy: "no-referrer", redirect: "error" });
    if (!answer.ok || !/^application\/json\b/i.test(answer.headers.get("Content-Type") || "")) throw new Error("answer");
    const ack = await answer.json();
    if (!ack || ack.ok !== true || typeof ack.receipt !== "string" || !/^[A-Za-z0-9_-]{4,64}$/.test(ack.receipt)) throw new Error("answer");
    return ack.receipt;
  };

  if (!endpoint) {
    /* not open: nothing leaves this page. The visitor may keep their own draft. */
    say("Proposals are not open yet.");
    if (draft) {
      draft.hidden = false;
      draft.addEventListener("click", () => {
        const body = entries();
        if (!body.name && !body.email && !body.link && !body.note) return say("There is nothing to save yet.", true);
        const text = ["Proposal draft. Not sent.", "", "Name: " + body.name, "Email: " + body.email, "Link: " + body.link, "About: " + body.note, ""].join("\n");
        const link = document.createElement("a");
        link.href = URL.createObjectURL(new Blob([text], { type: "text/plain" }));
        link.download = "proposal-draft.txt";
        link.click();
        setTimeout(() => URL.revokeObjectURL(link.href), 4000);
        say("Draft saved to this device. Nothing was sent.");
      });
    }
    return;
  }
  button.disabled = false;
  /* the sentence that says proposals are sent and read appears only when they can be */
  const lead = document.querySelector(".pub-propose-lead");
  if (lead && lead.dataset.open) lead.textContent = lead.dataset.open;

  form.addEventListener("submit", async ev => {
    ev.preventDefault();
    const body = entries();
    const wrong = (field, text) => { say(text, true); form.elements[field].focus(); };
    if (!body.name) return wrong("name", "Please add your name.");
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/.test(body.email)) return wrong("email", "Please check the email address.");
    if (!web(body.link)) return wrong("link", "Please paste the full link to the work, starting with https.");
    if (value("website")) return say("That did not send. Please try again in a moment.", true);   /* a field people never see was filled: nothing is sent */
    button.disabled = true;
    say("Sending…");
    try {
      const receipt = await deliver(body);
      const thanks = document.createElement("p");
      thanks.className = "pub-propose-thanks";
      thanks.setAttribute("role", "status");
      thanks.tabIndex = -1;
      thanks.textContent = "Thank you. Your proposal was received. We will reply to " + body.email + ". Reference " + receipt + ".";
      form.replaceWith(thanks);
      thanks.focus();
    } catch (error) {
      button.disabled = false;
      /* an answer can be lost after the server has stored the proposal, so the page claims only what it knows */
      say("We could not confirm delivery. Your entries are still here.", true);
    }
  });
})();
