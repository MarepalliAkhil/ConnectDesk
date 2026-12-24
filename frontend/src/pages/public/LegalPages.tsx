import type { ReactNode } from 'react';
import { useDocumentTitle } from '@/lib/hooks';
import { assistantName, brand, featureOn } from '@/lib/product';

/*
 * TEMPLATES, not legal advice. They describe what the starter does. Before real customers use your product,
 * rewrite both for your business and have them checked.
 */
function Legal({ title, children }: { title: string; children: ReactNode }) {
  useDocumentTitle(title);
  return (
    <article className="glass-strong mx-auto flex max-w-3xl flex-col gap-4 rounded-xl2 p-6 text-ink-soft sm:p-10 [&_h2]:mt-2 [&_h2]:font-display [&_h2]:text-lg [&_h2]:font-semibold [&_h2]:text-ink">
      <h1 className="font-display text-3xl font-semibold text-ink">{title}</h1>
      {children}
    </article>
  );
}

export function TermsPage() {
  return (
    <Legal title="Terms">
      <p>
        {brand.name} is a demonstration project by {brand.author.name}. It is provided as it is, without any warranty, and may change or
        stop at any time.
      </p>
      <h2>Your account</h2>
      <p>Keep your password to yourself. You are responsible for what happens in your account and for the people you invite.</p>
      <h2>Fair use</h2>
      <p>Do not try to reach other people’s data, overload the service, send spam or upload anything unlawful.</p>
      <h2>Your content</h2>
      <p>What you add stays yours. We store it only to provide the service.</p>
    </Legal>
  );
}

export function PrivacyPage() {
  return (
    <Legal title="Privacy">
      <h2>What we keep</h2>
      <p>
        Your name, email address, organisation and role; what you add to {brand.name}; and a log of sensitive actions with the network address
        they came from. Phone numbers are stored encrypted. Passwords are stored only as a one-way hash.
      </p>
      <h2>Who sees it</h2>
      <p>People in your organisation, according to their role. Other organisations never do. We do not sell data or show adverts.</p>
      <h2>Cookies</h2>
      <p>Only the cookies needed to keep you signed in and to protect forms. Your theme choice stays in your browser.</p>
      {featureOn('assistant') && (
        <>
          <h2>The assistant</h2>
          <p>
            When your organisation switches it on and you accept its notice, your questions to {assistantName} and the records it needs to
            answer may be sent to an AI service. You can withdraw your consent in your profile.
          </p>
        </>
      )}
      <h2>Email</h2>
      <p>We send account and activity emails. You can switch activity emails off in your profile.</p>
    </Legal>
  );
}
