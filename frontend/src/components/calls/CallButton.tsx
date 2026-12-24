import { Icon } from '@/components/Icon';
import { Button } from '@/components/ui';
import { useAuth } from '@/auth/AuthContext';
import { problemText } from '@/lib/api';
import { openSoftphone, usePhoneAction } from '@/lib/calls';
import { can } from '@/lib/policy';

/** Click to call. The number itself stays on the server. */
export function CallButton({
  target,
  name,
  label = 'Call',
  variant = 'secondary',
}: {
  target: { contact: string } | { callback: string };
  name: string;
  label?: string;
  variant?: 'primary' | 'secondary';
}) {
  const { user } = useAuth();
  const act = usePhoneAction();
  if (!can(user!.role, 'phone.dial')) return null;
  return (
    <span className="inline-flex flex-col gap-1">
      <Button
        variant={variant}
        aria-label={`${label} ${name}`}
        disabled={act.isPending}
        onClick={() => act.mutate({ path: '/dial', body: target }, { onSuccess: openSoftphone })}
      >
        <Icon name="phone" className="h-4 w-4" /> {label}
      </Button>
      {act.isError && (
        <span role="alert" className="max-w-60 text-xs font-medium text-danger">
          {problemText(act.error)}
        </span>
      )}
    </span>
  );
}
