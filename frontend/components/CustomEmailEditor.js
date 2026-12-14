"use client";

import { useState } from "react";
import { api } from "../lib/api";

export default function CustomEmailEditor({ campaign, email, subject, previewText, language, onSaved }) {
  const [open, setOpen] = useState(false);
  const [source, setSource] = useState(email.custom_html || "");
  const [ownSubject, setOwnSubject] = useState(email.subject || "");
  const [ownPreview, setOwnPreview] = useState(email.preview_text || "");
  const [rendered, setRendered] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [saved, setSaved] = useState(false);
  const ref = email.ref || "E1";
  const preview = previewText ?? ownPreview;

  async function run(save) {
    setBusy(true);
    setError("");
    setSaved(false);
    try {
      if (save) {
        const fresh = await api.campaign(campaign.slug);
        const latest = (fresh.emails || []).find((row) => (row.ref || "E1") === ref);
        if (!latest) throw new Error("This draft no longer exists.");
        if ((latest.custom_html || "") !== (email.custom_html || "") &&
            !window.confirm("This email changed since you opened it. Replace its current HTML?")) return;
        const update = {
          ...latest, subject: subject ?? ownSubject, preview_text: preview, custom_html: source,
        };
        const updated = await api.updateEmails(campaign.slug, [update], {
          only_ref: ref, ...(language ? { email_language: language } : {}),
        });
        const current = updated.emails.find((row) => (row.ref || "E1") === ref);
        setRendered(current?.body_html || "");
        setSource(current?.custom_html || "");
        onSaved(updated);
        setSaved(true);
      } else {
        const result = await api.previewEmailHtml(campaign.slug, {
          ref, html: source, preview_text: preview,
        });
        setRendered(result.html);
      }
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div style={{ marginTop: 12 }}>
      <button type="button" className="btn btn-secondary btn-sm" onClick={() => setOpen(!open)}>
        {open ? "Close HTML editor" : email.custom_html ? "Edit custom HTML" : "Paste HTML"}
      </button>
      {open && (
        <div style={{ marginTop: 10 }}>
          {subject === undefined && <div className="field"><label>Subject
            <input className="input" value={ownSubject} onChange={(e) => setOwnSubject(e.target.value)} />
          </label></div>}
          {previewText === undefined && <div className="field"><label>Preview text
            <input className="input" value={ownPreview} onChange={(e) => setOwnPreview(e.target.value)} />
          </label></div>}
          <div className="field">
            <label htmlFor={"custom-email-" + ref}>Email HTML</label>
            <textarea id={"custom-email-" + ref} className="input" rows={8} spellCheck={false}
              style={{ fontFamily: "var(--mono)" }} value={source}
              onChange={(e) => { setSource(e.target.value); setRendered(""); setSaved(false); }} />
            <small className="hint">Paste HTML with inline styles. For a button, use data-sendwise-cta on its link.</small>
          </div>
          <div style={{ display: "flex", gap: 8 }}>
            <button type="button" className="btn btn-secondary btn-sm" disabled={busy || !source.trim()} onClick={() => run(false)}>Preview HTML</button>
            <button type="button" className="btn btn-primary btn-sm" disabled={busy || !source.trim()} onClick={() => run(true)}>Save HTML</button>
          </div>
          {error && <p role="alert">{error}</p>}
          {saved && <p role="status">Custom HTML saved.</p>}
          {rendered && <iframe title={"Custom HTML preview " + ref} srcDoc={rendered} sandbox=""
            style={{ width: "100%", height: 380, marginTop: 10, border: "1px solid var(--border)" }} />}
        </div>
      )}
    </div>
  );
}
