import { useState } from 'react';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { api, errorText } from '@/lib/api';
import { refreshDeskAi, type DeskCard } from '@/lib/deskai';
import { refreshDesk } from '@/lib/live';
import { Badge, Button, ErrorNote } from '../ui';

const STATUS: Record<DeskCard['status'], string> = {
  pending: 'Waiting for you',
  done: 'Done',
  cancelled: 'Cancelled',
  expired: 'Expired',
  failed: 'Did not work',
};

/** A Desk AI action, prepared but not done. Confirm runs it, with the person's permissions checked again. */
export function DeskCardView({ card: initial, onClose }: { card: DeskCard; onClose?: () => void }) {
  const client = useQueryClient();
  const [card, setCard] = useState(initial);
  const decide = useMutation({
    mutationFn: (what: 'confirm' | 'cancel') => api<DeskCard>(`/desk-ai/cards/${card.id}/${what}`, { method: 'POST' }),
    onSuccess: (next) => {
      setCard(next);
      if (next.status === 'done') {
        refreshDesk(client);
        refreshDeskAi(client);
      }
      if (next.status === 'cancelled') onClose?.();
    },
  });
  return (
    <div className="rounded-xl border border-primary/40 bg-surface p-3" role="group" aria-label="Proposed action">
      <Badge tone={card.status === 'done' ? 'success' : card.status === 'pending' ? 'info' : 'neutral'}>{STATUS[card.status]}</Badge>
      <p className="mt-2 whitespace-pre-line break-words text-sm text-ink">{card.result?.summary || card.summary}</p>
      {decide.isError && (
        <div className="mt-2">
          <ErrorNote>{errorText(decide.error)}</ErrorNote>
        </div>
      )}
      {card.status === 'pending' && (
        <div className="mt-3 flex flex-wrap gap-2">
          <Button onClick={() => decide.mutate('confirm')} disabled={decide.isPending}>
            Confirm
          </Button>
          <Button variant="ghost" onClick={() => decide.mutate('cancel')} disabled={decide.isPending}>
            Cancel
          </Button>
        </div>
      )}
    </div>
  );
}
