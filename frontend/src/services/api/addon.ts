import { api } from './client'

/** What the addon of the game sends by mail: the API makes the code, and the page only carries it (backend/app/services/addon_codes.py). */
export interface GoldList {
  /** Null: there is nothing to send. */
  code: string | null
  mails: { what: string; to: string; gold: number; subject: string }[]
  total: number
  left_out: { what: string; gold: number | null; why: string }[]
  /** What to do with it, step by step. */
  how: string[]
}

export interface SentAnswer {
  says: string
  /** What whoever pasted it has still to send. */
  left: string | null
  rows: { what: string; gold: number; outcome: 'done' | 'already' | 'refused'; says: string }[]
}

export type Giver = 'customer' | 'advertiser'

/** A mail that the addon of an admin saw in their mailbox, and what would happen if they say yes to it. */
export interface ArrivedMail {
  sender: string
  code: string
  copper: number
  /** When it arrived: as the addon says it, and as any other time of the API. */
  at: number
  arrived_at: string
  gold: number
  order_number: string | null
  service: string | null
  customer: string | null
  /** Of an order that they collect, or did: then somebody has to say who gave the gold. */
  advertiser: string | null
  arrived_before: number | null
  given_by: Giver | null
  outcomes: {
    given_by: Giver; happens: string | null; left: number | null; why_not: string | null
    /** It is for a seat that somebody else has: its order ends, and its gold goes back. */
    gives_back?: boolean
  }[]
  notes: string[]
  /** Why it has no tick. An admin who knows better can tick it. */
  doubts: string[]
  /** It cannot be written down. */
  why_not: string | null
  tick: boolean
}

export interface Arrived {
  character: string
  mails: ArrivedMail[]
}

export interface TickedMail extends Pick<ArrivedMail, 'sender' | 'code' | 'copper' | 'at'> {
  arrived_before: number
  given_by: Giver
  sure: boolean
  /** They read that the seat is taken and its gold goes back. */
  give_back: boolean
}

export interface ArrivedAnswer {
  says: string
  rows: { order_number: string | null; gold: number; outcome: 'done' | 'refused'; says: string }[]
}

export const addonApi = {
  /** The gold of the orders that somebody collects, or of one of them. */
  handOvers: (order?: string) => api.get<GoldList>('/addon/hand-overs', { params: { order } }),
  /** The payouts that this admin opened and nobody has sent, or only these ones. */
  payouts: (kind: 'booster' | 'advertiser', ids?: string[]) =>
    api.get<GoldList>(`/addon/payouts/${kind}`, { params: { ids }, paramsSerializer: { indexes: null } }),
  sent: (code: string) => api.post<SentAnswer>('/addon/sent', { code }),
  arrived: (code: string) => api.post<Arrived>('/addon/arrived', { code }),
  writeArrived: (character: string, mails: TickedMail[]) => api.post<ArrivedAnswer>('/addon/arrived/write', { character, mails }),
}
