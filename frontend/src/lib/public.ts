import { useQuery } from '@tanstack/react-query';
import { useRef } from 'react';
import { useSearchParams } from 'react-router-dom';
import { api, qs } from './api';
import type { Ref } from './types';

export interface PublicDesk {
  name: string;
  greeting: string;
  teams: Ref[];
}

/** The business this public page is for: named in the address (?desk=…), else the server's choice. */
export function usePublicDesk() {
  const [params] = useSearchParams();
  const key = params.get('desk') ?? '';
  const desk = useQuery({ queryKey: ['public-desk', key], queryFn: () => api<PublicDesk>(`/public/desk${qs({ desk: key })}`) });
  return { key, desk };
}

/** What the server uses to tell people from robots: when the page was opened, and a field nobody sees. */
export function useOpenedAt() {
  return useRef(Date.now()).current;
}
