import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react';
import { useMutation } from '@tanstack/react-query';
import { HiddenField } from '@/components/HiddenField';
import { Icon } from '@/components/Icon';
import { Button, ErrorNote, PageLoader, TextAreaField, TextField } from '@/components/ui';
import { api, ApiError, errorText, problemText } from '@/lib/api';
import { useDocumentTitle, useNoIndex } from '@/lib/hooks';
import { useSocket } from '@/lib/live';
import { brand, storageKey } from '@/lib/product';
import { useOpenedAt, usePublicDesk, type PublicDesk } from '@/lib/public';

interface ChatMessage {
  id: string;
  from: 'visitor' | 'team';
  author: string;
  body: string;
  created_at: string;
}
interface Chat {
  business: string;
  ended: boolean;
  messages: ChatMessage[];
}

/* The visitor's secret is kept in this browser, so a reload carries on with the same chat. Inside another
   website the browser may refuse storage; the chat then lasts until the page is closed. */
const slot = (desk: string) => storageKey(`chat-${desk || 'default'}`);
function recall(desk: string): string {
  try {
    return window.localStorage.getItem(slot(desk)) ?? '';
  } catch {
    return '';
  }
}
function keep(desk: string, token: string) {
  try {
    if (token) window.localStorage.setItem(slot(desk), token);
    else window.localStorage.removeItem(slot(desk));
  } catch {
    // no storage: see above
  }
}

const time = new Intl.DateTimeFormat(undefined, { hour: 'numeric', minute: '2-digit' });

function StartForm({ desk, deskKey, onStart }: { desk: PublicDesk; deskKey: string; onStart: (token: string, chat: Chat) => void }) {
  const started_at = useOpenedAt();
  const [values, setValues] = useState({ name: '', email: '', message: '', website: '' });
  const start = useMutation({
    mutationFn: () =>
      api<Chat & { token?: string; detail?: string }>('/public/chat', { method: 'POST', body: { ...values, desk: deskKey, started_at } }),
    onSuccess: (data) => data.token && onStart(data.token, data),
  });
  const errors = start.error instanceof ApiError ? start.error.fieldErrors : {};
  const field = (name: 'name' | 'email' | 'message') => ({
    value: values[name],
    error: errors[name],
    required: true,
    onChange: (e: { target: { value: string } }) => setValues({ ...values, [name]: e.target.value }),
  });
  return (
    <form
      noValidate
      className="flex flex-col gap-4 overflow-y-auto p-4"
      onSubmit={(e: FormEvent) => {
        e.preventDefault();
        start.mutate();
      }}
    >
      <p className="text-ink-soft">{desk.greeting}</p>
      {start.isError && <ErrorNote>{errorText(start.error)}</ErrorNote>}
      {start.data?.detail && (
        <p role="status" className="text-sm text-ink">
          {start.data.detail}
        </p>
      )}
      <TextField label="Your name" autoComplete="name" {...field('name')} />
      <TextField label="Email" type="email" autoComplete="email" {...field('email')} />
      <TextAreaField label="How can we help?" maxLength={2000} {...field('message')} />
      <HiddenField value={values.website} onChange={(website) => setValues({ ...values, website })} />
      <Button type="submit" disabled={start.isPending}>
        {start.isPending ? 'Starting…' : 'Start chat'}
      </Button>
    </form>
  );
}

function ChatWindow({ token, first, onGone }: { token: string; first: Chat | null; onGone: () => void }) {
  const [chat, setChat] = useState<Chat | null>(first);
  const [text, setText] = useState('');
  const box = useRef<HTMLDivElement>(null);
  const gone = useRef(onGone);
  gone.current = onGone;
  const headers = { 'X-Chat-Token': token };

  const add = useCallback(
    (message: ChatMessage) =>
      setChat((now) => (now && !now.messages.some((m) => m.id === message.id) ? { ...now, messages: [...now.messages, message] } : now)),
    [],
  );
  const load = useCallback(async () => {
    try {
      setChat(await api<Chat>('/public/chat', { headers: { 'X-Chat-Token': token } }));
    } catch (error) {
      if (error instanceof ApiError && error.status === 404) gone.current();
    }
  }, [token]);
  // Answers arrive over the socket at once; asking now and then covers a connection that dropped.
  useEffect(() => {
    void load();
    const timer = setInterval(load, 15_000);
    return () => clearInterval(timer);
  }, [load]);
  useSocket<{ kind: string; message?: ChatMessage }>(
    () => api<{ ticket: string }>('/public/chat/socket', { method: 'POST', headers }),
    (event) => event.kind === 'chat_message' && event.message && add(event.message),
  );
  const send = useMutation({
    mutationFn: (body: string) => api<ChatMessage>('/public/chat', { method: 'POST', headers, body: { body } }),
    onSuccess: (message) => {
      setText('');
      add(message);
    },
  });
  const count = chat?.messages.length ?? 0;
  useEffect(() => {
    if (box.current) box.current.scrollTop = box.current.scrollHeight;
  }, [count]);
  if (!chat) return <PageLoader />;
  return (
    <>
      <div ref={box} role="log" aria-label="Messages" tabIndex={0} className="relative min-h-0 flex-1 overflow-y-auto p-4">
        <ul className="flex flex-col gap-3">
          {chat.messages.map((m) => (
            <li
              key={m.id}
              className={`max-w-[85%] rounded-xl px-3 py-2 text-sm ${
                m.from === 'visitor' ? 'self-end bg-primary-soft text-ink' : 'self-start border border-ink/15 bg-canvas text-ink'
              }`}
            >
              <p className="text-xs text-ink-soft">
                {m.from === 'visitor' ? 'You' : m.author || chat.business}, {time.format(new Date(m.created_at))}
              </p>
              <p className="mt-0.5 whitespace-pre-line break-words">{m.body}</p>
            </li>
          ))}
        </ul>
        {!chat.messages.some((m) => m.from === 'team') && (
          <p className="mt-4 text-sm text-muted">We have your message. Somebody will answer here.</p>
        )}
      </div>
      {chat.ended ? (
        <div className="border-t border-ink/10 p-4 text-sm text-ink-soft">
          <p className="mb-3">This chat has ended.</p>
          <Button variant="secondary" onClick={onGone}>
            Start a new chat
          </Button>
        </div>
      ) : (
        <form
          noValidate
          className="border-t border-ink/10 p-3"
          onSubmit={(e: FormEvent) => {
            e.preventDefault();
            if (text.trim()) send.mutate(text.trim());
          }}
        >
          {send.isError && <ErrorNote>{problemText(send.error)}</ErrorNote>}
          <div className="flex items-end gap-2">
            <div className="min-w-0 flex-1">
              <TextField label="Your message" autoComplete="off" maxLength={2000} value={text} onChange={(e) => setText(e.target.value)} />
            </div>
            <Button type="submit" aria-label="Send" className="min-h-12" disabled={send.isPending || !text.trim()}>
              <Icon name="send" />
            </Button>
          </div>
        </form>
      )}
    </>
  );
}

/** /widget: the chat a visitor sees, made to sit in a small frame on the business's own website. */
export function WidgetPage() {
  useDocumentTitle('Chat');
  useNoIndex();
  const { key, desk } = usePublicDesk();
  const [token, setToken] = useState(() => recall(key));
  const [first, setFirst] = useState<Chat | null>(null);
  return (
    <main className="mx-auto flex h-dvh w-full max-w-lg flex-col p-2">
      <div className="glass-strong flex min-h-0 flex-1 flex-col overflow-hidden rounded-xl2">
        <header className="border-b border-ink/10 bg-primary px-4 py-3 text-on-primary">
          <h1 className="font-display text-lg font-semibold">{desk.data ? `Chat with ${desk.data.name}` : 'Chat'}</h1>
        </header>
        {desk.isPending && <PageLoader />}
        {desk.isError && (
          <div className="p-4">
            <ErrorNote>This chat is not available. Please use the link on the website.</ErrorNote>
          </div>
        )}
        {desk.data &&
          (token ? (
            <ChatWindow
              key={token}
              token={token}
              first={first}
              onGone={() => {
                keep(key, '');
                setToken('');
              }}
            />
          ) : (
            <StartForm
              desk={desk.data}
              deskKey={key}
              onStart={(secret, chat) => {
                keep(key, secret);
                setFirst(chat);
                setToken(secret);
              }}
            />
          ))}
        <p className="border-t border-ink/10 px-4 py-2 text-center text-xs text-muted">Chat by {brand.name}</p>
      </div>
    </main>
  );
}
