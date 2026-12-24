import { useEffect, useMemo, useRef, useState, type KeyboardEvent } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Icon } from '@/components/Icon';
import { Badge, Button, Card, ErrorNote, PageLoader, SelectField, SuccessNote, TextAreaField, TextField } from '@/components/ui';
import { api, problemText } from '@/lib/api';
import type { MenuOption, Tree, TreeProblem } from '@/lib/calls';
import { useTeams } from '@/lib/desk';

const ACTIONS: Record<string, string> = {
  queue: 'Wait for a team',
  menu: 'Open another menu',
  message: 'Play a message',
  voicemail: 'Take a voicemail',
};
const DIGITS = ['1', '2', '3', '4', '5', '6', '7', '8', '9', '0'];

/** One line of the drawn tree: a menu, or option `index` of a menu. */
export interface TreeNode {
  id: string;
  menu: string;
  index: number | null;
  level: number;
  parent: string | null;
}

/** The lines from top to bottom. A menu that was shown already is not entered again, so a loop cannot hang the page. */
// eslint-disable-next-line react-refresh/only-export-components -- read by the tests
export function treeNodes(tree: Tree): TreeNode[] {
  const out: TreeNode[] = [];
  const seen = new Set<string>();
  const walk = (menu: string, level: number, parent: string | null) => {
    if (!tree.menus[menu] || seen.has(menu)) return;
    seen.add(menu);
    const id = `menu-${menu}`;
    out.push({ id, menu, index: null, level, parent });
    tree.menus[menu].options.forEach((o, index) => {
      const option = `${id}-${index}`;
      out.push({ id: option, menu, index, level: level + 1, parent: id });
      if (o.action === 'menu' && o.menu) walk(o.menu, level + 2, option);
    });
  };
  walk(tree.start, 1, null);
  return out;
}

/** Without the menus nothing leads to any more. */
function pruned(tree: Tree): Tree {
  const reached = new Set(treeNodes(tree).map((n) => n.menu));
  return { ...tree, menus: Object.fromEntries(Object.entries(tree.menus).filter(([key]) => reached.has(key))) };
}

function OptionForm({ option, taken, onChange }: { option: MenuOption; taken: string[]; onChange: (o: MenuOption) => void }) {
  const teams = useTeams();
  const needsTeam = option.action === 'queue' || option.action === 'voicemail';
  return (
    <div className="flex flex-col gap-3">
      <SelectField label="Key" value={option.digit} onChange={(e) => onChange({ ...option, digit: e.target.value })}>
        {DIGITS.map((d) => (
          <option key={d} value={d} disabled={taken.includes(d) && d !== option.digit}>
            {d}
          </option>
        ))}
      </SelectField>
      <TextField
        label="Name of the option"
        maxLength={60}
        value={option.label}
        onChange={(e) => onChange({ ...option, label: e.target.value })}
      />
      <SelectField
        label="What happens"
        value={option.action}
        onChange={(e) =>
          onChange({
            digit: option.digit,
            label: option.label,
            action: e.target.value as MenuOption['action'],
            ...(option.team && { team: option.team }),
          })
        }
      >
        {!option.action && <option value="">Choose…</option>}
        {Object.entries(ACTIONS).map(([key, label]) => (
          <option key={key} value={key}>
            {label}
          </option>
        ))}
      </SelectField>
      {needsTeam && (
        <SelectField label="Team" value={option.team ?? ''} onChange={(e) => onChange({ ...option, team: e.target.value })}>
          <option value="">Choose…</option>
          {teams.data?.results.map((t) => (
            <option key={t.id} value={t.id}>
              {t.name}
            </option>
          ))}
        </SelectField>
      )}
      {option.action === 'message' && (
        <TextAreaField
          label="Message"
          hint="Read to the caller, then the call ends."
          maxLength={500}
          value={option.text ?? ''}
          onChange={(e) => onChange({ ...option, text: e.target.value })}
        />
      )}
    </div>
  );
}

function Editor({ saved, readOnly }: { saved: Tree; readOnly: boolean }) {
  const client = useQueryClient();
  const teams = useTeams();
  const [tree, setTree] = useState(saved);
  const [selected, setSelected] = useState(`menu-${saved.start}`);
  const [problems, setProblems] = useState<TreeProblem[]>([]);
  const [gone, setGone] = useState<{ tree: Tree; what: string } | null>(null);
  const list = useRef<HTMLUListElement>(null);
  const form = useRef<HTMLDivElement>(null);
  const nodes = useMemo(() => treeNodes(tree), [tree]);
  const node = nodes.find((n) => n.id === selected) ?? nodes[0];
  const changed = JSON.stringify(tree) !== JSON.stringify(saved);
  const save = useMutation({
    mutationFn: () => api<{ tree: Tree; problems: TreeProblem[] }>('/phone/ivr', { method: 'PUT', body: { tree } }),
    onSuccess: (data) => {
      client.setQueryData(['ivr'], data);
      setTree(data.tree);
      setGone(null);
      void client.invalidateQueries({ queryKey: ['simulator'] });
    },
  });
  // The server's own check, a moment after the last change.
  useEffect(() => {
    if (!changed) return setProblems([]);
    const timer = setTimeout(() => {
      api<{ problems: TreeProblem[] }>('/phone/ivr', { method: 'PUT', body: { tree, check: true } })
        .then((data) => setProblems(data.problems))
        .catch(() => undefined); // saving checks again
    }, 400);
    return () => clearTimeout(timer);
  }, [tree, changed]);

  const change = (next: Tree) => {
    save.reset();
    setTree(next);
  };
  const setMenu = (key: string, menu: Tree['menus'][string]) => change({ ...tree, menus: { ...tree.menus, [key]: menu } });
  const focusNode = (id: string) => {
    setSelected(id);
    requestAnimationFrame(() => document.getElementById(id)?.focus());
  };
  const setOption = (key: string, index: number, option: MenuOption) => {
    const next = { ...tree, menus: { ...tree.menus } };
    if (option.action === 'menu' && !option.menu) {
      // A new menu, so that every option leads somewhere of its own and no loop can be drawn.
      let n = 2;
      while (next.menus[`menu-${n}`]) n += 1;
      option = { ...option, menu: `menu-${n}` };
      next.menus[`menu-${n}`] = { prompt: '', options: [] };
    }
    next.menus[key] = { ...next.menus[key], options: next.menus[key].options.map((o, i) => (i === index ? option : o)) };
    change(pruned(next));
  };
  const addOption = (key: string) => {
    const { options } = tree.menus[key];
    const digit = DIGITS.find((d) => !options.some((o) => o.digit === d));
    if (!digit) return;
    setMenu(key, { ...tree.menus[key], options: [...options, { digit, label: '', action: '' }] });
    setSelected(`menu-${key}-${options.length}`);
    requestAnimationFrame(() => form.current?.querySelector<HTMLElement>('input')?.focus());
  };
  const removeOption = (key: string, index: number) => {
    const menu = tree.menus[key];
    const option = menu.options[index];
    setGone({ tree, what: `Key ${option.digit}${option.label && `, ${option.label},`} was removed.` });
    save.reset();
    setTree(pruned({ ...tree, menus: { ...tree.menus, [key]: { ...menu, options: menu.options.filter((_, i) => i !== index) } } }));
    focusNode(`menu-${key}`);
  };

  const onKey = (e: KeyboardEvent) => {
    const at = nodes.findIndex((n) => n.id === node.id);
    const move: Record<string, string | null | undefined> = {
      ArrowDown: nodes[at + 1]?.id,
      ArrowUp: nodes[at - 1]?.id,
      ArrowLeft: node.parent,
      ArrowRight: nodes[at + 1]?.level > node.level ? nodes[at + 1].id : null,
      Home: nodes[0].id,
      End: nodes[nodes.length - 1].id,
    };
    if (e.key in move) {
      e.preventDefault();
      if (move[e.key]) focusNode(move[e.key]!);
    } else if (e.key === 'Enter' || e.key === ' ') {
      e.preventDefault();
      form.current?.querySelector<HTMLElement>('input, textarea, select')?.focus();
    } else if (e.key === 'Delete' && node.index !== null && !readOnly) {
      e.preventDefault();
      removeOption(node.menu, node.index);
    }
  };

  const text = (n: TreeNode) => {
    const menu = tree.menus[n.menu];
    if (n.index === null) return { title: n.menu === tree.start ? 'First menu' : 'Menu', detail: menu.prompt || 'Nothing to hear yet' };
    const o = menu.options[n.index];
    const team = teams.data?.results.find((t) => t.id === o.team)?.name;
    const detail = {
      queue: `waits for ${team ?? 'a team'}`,
      voicemail: `voicemail for ${team ?? 'a team'}`,
      message: `hears: ${o.text ?? ''}`,
      menu: 'opens another menu',
      '': 'leads nowhere yet',
    };
    return { title: `${o.digit}  ${o.label || 'No name'}`, detail: detail[o.action] };
  };
  const wrong = (n: TreeNode) =>
    problems.some((p) => p.menu === n.menu && (n.index === null ? !p.digit : p.digit === tree.menus[n.menu].options[n.index].digit));
  const menu = tree.menus[node.menu];
  return (
    <div className="flex flex-col gap-4">
      <div className="grid gap-5 lg:grid-cols-[minmax(0,1fr)_20rem]">
        <div>
          <ul
            ref={list}
            role="tree"
            aria-label="Phone menu"
            aria-describedby="tree-keys"
            onKeyDown={onKey}
            className="flex flex-col gap-1.5"
          >
            {nodes.map((n) => {
              const { title, detail } = text(n);
              const on = n.id === node.id;
              return (
                <li
                  key={n.id}
                  id={n.id}
                  role="treeitem"
                  aria-level={n.level}
                  aria-selected={on}
                  tabIndex={on ? 0 : -1}
                  onClick={() => focusNode(n.id)}
                  style={{ marginLeft: `${(n.level - 1) * 1.1}rem` }}
                  className={`relative cursor-pointer rounded-xl border px-3 py-2 text-sm focus:outline-none focus-visible:ring-2 focus-visible:ring-primary ${
                    on ? 'border-primary bg-primary-soft' : 'border-ink/10 bg-surface hover:border-primary'
                  } ${n.level > 1 ? 'before:absolute before:-left-3 before:top-1/2 before:h-px before:w-3 before:bg-ink/25' : ''}`}
                >
                  <span className={n.index === null ? 'font-semibold text-ink' : 'font-medium text-ink'}>{title}</span>{' '}
                  {wrong(n) && <Badge tone="danger">Fix this</Badge>}
                  <span className="line-clamp-2 break-words text-ink-soft">{detail}</span>
                </li>
              );
            })}
          </ul>
          <p id="tree-keys" className="mt-2 text-xs text-muted">
            Keyboard: arrows move, Enter edits{readOnly ? '' : ', Delete removes an option'}.
          </p>
        </div>
        <div ref={form} role="group" aria-label="Selected part of the menu" className="self-start rounded-xl border border-ink/10 p-4">
          <fieldset disabled={readOnly} className="flex min-w-0 flex-col gap-3">
            <legend className="sr-only">Selected part of the menu</legend>
            {node.index === null ? (
              <>
                <TextAreaField
                  label="What the caller hears"
                  maxLength={300}
                  value={menu.prompt}
                  onChange={(e) => setMenu(node.menu, { ...menu, prompt: e.target.value })}
                />
                {!readOnly && (
                  <Button variant="secondary" disabled={menu.options.length >= 10} onClick={() => addOption(node.menu)}>
                    <Icon name="plus" className="h-4 w-4" /> Add an option
                  </Button>
                )}
              </>
            ) : (
              <>
                <OptionForm
                  key={node.id}
                  option={menu.options[node.index]}
                  taken={menu.options.map((o) => o.digit)}
                  onChange={(o) => setOption(node.menu, node.index!, o)}
                />
                {!readOnly && (
                  <Button variant="ghost" onClick={() => removeOption(node.menu, node.index!)}>
                    <Icon name="trash" className="h-4 w-4" /> Remove this option
                  </Button>
                )}
              </>
            )}
          </fieldset>
        </div>
      </div>
      {gone && (
        <p role="status" className="text-sm text-ink-soft">
          {gone.what}{' '}
          <button
            type="button"
            className="min-h-9 font-semibold text-primary-strong underline"
            onClick={() => {
              setTree(gone.tree);
              setGone(null);
            }}
          >
            Undo
          </button>
        </p>
      )}
      {problems.length > 0 && (
        <div role="status" className="rounded-xl bg-warning-soft px-4 py-3 text-sm text-warning">
          <p className="font-semibold">Before this menu can be used:</p>
          <ul className="list-disc pl-5">
            {[...new Set(problems.map((p) => p.message))].map((m) => (
              <li key={m}>{m}</li>
            ))}
          </ul>
        </div>
      )}
      {save.isError && <ErrorNote>{problemText(save.error)}</ErrorNote>}
      {save.isSuccess && <SuccessNote>Saved. The next caller hears it.</SuccessNote>}
      {!readOnly && (
        <Button className="self-start" disabled={!changed || problems.length > 0 || save.isPending} onClick={() => save.mutate()}>
          {save.isPending ? 'Saving…' : 'Save phone menu'}
        </Button>
      )}
    </div>
  );
}

export function IvrCard({ readOnly }: { readOnly: boolean }) {
  const data = useQuery({ queryKey: ['ivr'], queryFn: () => api<{ tree: Tree }>('/phone/ivr') });
  return (
    <Card>
      <h2 className="font-display text-lg font-semibold text-ink">Phone menu</h2>
      <p className="mb-4 mt-1 text-sm text-muted">
        What callers hear and where each key leads. Every key needs a target, and no menu may lead back to itself.
      </p>
      {data.isPending && <PageLoader />}
      {data.isError && <ErrorNote onRetry={() => void data.refetch()}>We could not load the menu.</ErrorNote>}
      {data.data && <Editor saved={data.data.tree} readOnly={readOnly} />}
    </Card>
  );
}
