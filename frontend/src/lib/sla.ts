import { useEffect, useState } from 'react';
import type { Sla, Target, TargetState } from './types';

const SOON = 0.2;

/** "3 h 20 min", and seconds in the last hour, when they start to matter. */
export function duration(seconds: number): string {
  const s = Math.floor(Math.abs(seconds));
  const [hours, minutes, rest] = [Math.floor(s / 3600), Math.floor((s % 3600) / 60), s % 60];
  if (hours) return `${hours} h ${minutes} min`;
  return minutes ? `${minutes} min ${String(rest).padStart(2, '0')} s` : `${rest} s`;
}

/** A target `passed` seconds after the server worked it out. The same rules as backend/tickets/sla.py. */
export function advance(target: Target, passed: number): { left: number; state: TargetState } {
  const left = target.left - passed;
  if (target.state === 'met') return { left, state: 'met' };
  if (left < 0) return { left, state: 'breached' };
  return { left, state: left < SOON * target.target ? 'soon' : 'ok' };
}

/** Seconds since `since`, counted on while `running` (the desk is open and nobody is waiting for the customer). */
export function usePassed(running: boolean, since: number, everyMs = 1000): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (!running) return;
    setNow(Date.now());
    const timer = setInterval(() => setNow(Date.now()), everyMs);
    return () => clearInterval(timer);
  }, [running, since, everyMs]);
  return running ? Math.max(0, (now - since) / 1000) : 0;
}

/** The target a list shows: the one that comes first. */
export const nextTarget = (sla: Sla): Target => (sla.next === 'first_response' && sla.first_response) || sla.resolution;
