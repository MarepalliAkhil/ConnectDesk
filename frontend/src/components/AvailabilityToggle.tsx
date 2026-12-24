import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useAuth } from '@/auth/AuthContext';
import { api } from '@/lib/api';
import { can } from '@/lib/policy';

/** Available or away: tickets assigned in turn skip people who are away. Asking every minute is also how
 * the server knows who is online. */
export function AvailabilityToggle() {
  const { user } = useAuth();
  const client = useQueryClient();
  const status = useQuery({
    queryKey: ['availability'],
    queryFn: () => api<{ away: boolean }>('/desk/availability'),
    refetchInterval: 60_000,
  });
  const change = useMutation({
    mutationFn: (away: boolean) => api<{ away: boolean }>('/desk/availability', { method: 'PUT', body: { away } }),
    onSuccess: (data) => {
      client.setQueryData(['availability'], data);
      void client.invalidateQueries({ queryKey: ['teams'] });
      void client.invalidateQueries({ queryKey: ['home'] });
    },
  });
  if (!status.data || !can(user?.role ?? null, 'desk.availability_update')) return null;
  const { away } = status.data;
  return (
    <button
      type="button"
      role="switch"
      aria-checked={!away}
      aria-label="Available for new tickets"
      disabled={change.isPending}
      onClick={() => change.mutate(!away)}
      className="glass-pill press inline-flex min-h-10 items-center gap-2 whitespace-nowrap rounded-full px-3 text-sm font-semibold text-ink"
    >
      <span aria-hidden="true" className={`h-2.5 w-2.5 rounded-full ${away ? 'border-2 border-muted' : 'bg-success'}`} />
      {away ? 'Away' : 'Available'}
    </button>
  );
}
