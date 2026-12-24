import { useEffect, useState } from 'react';
import { onOrgChanged } from '@/lib/api';
import { brand } from '@/lib/product';
import { Dialog } from './Dialog';
import { Button } from './ui';

/** Another tab switched organisation: this one shows records of the old one, so it must reload. */
export function OrgChangedNotice() {
  const [changed, setChanged] = useState(false);
  useEffect(() => onOrgChanged(() => setChanged(true)), []);
  if (!changed) return null;
  const reload = () => window.location.assign(brand.home);
  return (
    <Dialog title="You switched organisation in another tab" onClose={reload}>
      <p className="text-ink-soft">This tab still shows the previous one. Nothing was changed. Reload to carry on.</p>
      <Button className="mt-4" onClick={reload} data-autofocus>
        Reload
      </Button>
    </Dialog>
  );
}
