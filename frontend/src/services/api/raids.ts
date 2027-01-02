import { api } from './client'
import type { Region } from '../../types/region'

/** What a run sells: a type of seat, or an item that a customer can pay for on top of their seat. */
export type RaidPriceKind = 'seat' | 'item'

/** A line of the price list of a raid. 0 where it is not sold. */
export interface RaidPrice {
  id: string
  kind: RaidPriceKind
  name: string
  description: string
  price_eu: number
  price_us: number
  price_kr: number
  price_tw: number
  is_active: boolean
}

/** A new one has no id yet. */
export type RaidPriceData = Omit<RaidPrice, 'id'> & { id?: string }

export interface RunRaid {
  id: string
  name: string
  description: string
  image_url: string | null
  estimated_minutes: number | null
}

/** A run as anybody reads it. The times are in UTC, without a zone. */
export interface RaidRun {
  number: number
  name: string
  status: string
  service: RunRaid
  region: Region
  armor: string | null
  /** Who can go: "both", "alliance" or "horde". */
  faction?: string
  /** Null: nobody leads it, or they have not said it. Not who they are. */
  leader_faction?: string | null
  /** By the faction of a customer: how they get in, if the leader may not be able to invite them. */
  gets_in?: Record<string, string>
  start_at: string
  cancel_until: string
  sales_close_at: string
  seats: number
  seats_left: number
  boosters: number
  /** What the button of a seat says. */
  sales: string
  sale: { name: string; ends_at: string } | null
  sells: {
    id: string; kind: RaidPriceKind; name: string; description: string; price: number; full_price: number; left: number
    /** How many of the customers who have it wear each one. */
    armors?: Record<string, number>
  }[]
}

/** What an order bought in a run, and how that is now. */
export interface SeatOfOrder {
  run_number: number
  run_name: string
  run_status: string
  raid: string
  start_at: string
  estimated_minutes: number | null
  cancel_until: string
  sales_close_at: string
  seat: string
  description: string
  item: string | null
  item_description: string | null
  leader: string | null
  /** Who invites them, in the game. */
  leader_character: string | null
  /** How they get in, if the leader may not be able to invite them. */
  gets_in?: string | null
  /** Now, and everything that they paid comes back. */
  can_cancel: boolean
  /** It is too late for that: they can only say that they cannot come. */
  can_say_absent: boolean
  is_absent: boolean
  /** Its customer can send gold for it now. Not if they said that they sent it, nor with `hold`, nor once its sales are closed. */
  can_pay: boolean
  /** They do not send the gold yet: somebody else says that they paid for the last one. */
  hold: boolean
  /** Why its payment cannot be confirmed any more. */
  no_seat_left: string | null
  /** How it went, once its leader has said it. */
  bosses_killed?: number | null
  bosses_total?: number | null
  item_result?: string | null
  /** Why they do not agree with it. They say it once of each report. */
  objection?: string | null
  can_object?: boolean
  /** Gold and balance that went back since the run was closed, and why. */
  returned?: number
  return_why?: string
  /** It is closed, and they came. */
  can_review?: boolean
}

/** A run for whoever wants a seat in it, or has one. */
export interface SeatPage {
  run: RaidRun
  cannot_buy: string | null
  seat: (SeatOfOrder & { order_id: string; order_number: string; status: string }) | null
}

export interface SeatChoice {
  price_id: string
  item_id: string | null
  use_affiliate_balance: boolean
  use_loyalty_balance: boolean
}

export interface SeatData extends SeatChoice {
  character_name: string
  character_realm: string
  character_class: string
  faction: string
  expected_price: number
  expected_to_pay: number
  referral_code?: string
  order_id?: string
}

/** What a seat costs now to whoever asks. */
export interface SeatPrice {
  seat: number
  full_seat: number
  item: number
  price: number
  loyalty_discount_gold: number
  loyalty_discount_display: string | null
  affiliate_balance: number
  loyalty_balance: number
  affiliate_balance_used: number
  loyalty_balance_used: number
  to_pay: number
}

export interface AdminRun extends Omit<RaidRun, 'seats_left' | 'sales' | 'sale' | 'sells' | 'leader_faction' | 'gets_in'> {
  version: number
  roles: Record<string, number> | null
  leader: { user_id: string; name: string; character_class: string; spec: string; problem: string | null } | null
  leader_extra_bp: number
  boosters_rate_bp: number
  sells: {
    id: string; raid_price_id: string | null; kind: RaidPriceKind; name: string; description: string; price: number
    max_sold: number | null; taken: number
  }[]
  seats_taken: number
  spots_taken: number
  /** Somebody has bought a seat at any time, or a booster signed up: some things do not change since then. */
  bought: boolean
  signed_up: boolean
  /** Why another admin has to: whoever asks has a seat in it, and it is late for that seat. Null: they can. */
  cannot_cancel?: string | null
  /** Why another admin has to make whoever asks its leader. Null: they can do it. */
  cannot_lead?: string | null
  /** Why another admin writes what it pays: whoever asks leads it, or has a place in it. Null: they can. */
  cannot_write_pay?: string | null
}

export interface RunData {
  service_id: string
  region: Region
  start_at: string
  cancel_until: string
  sales_close_at: string
  seats: number
  boosters: number
  roles: Record<string, number> | null
  armor: string | null
  faction: string
  leader: { user_id: string; character_class: string; spec: string } | null
  leader_extra_bp: number
  boosters_rate_bp: number
  sells: { id?: string; raid_price_id?: string; price: number; max_sold: number | null }[]
  /** Of a run that is edited: the leader of before stays as a booster, if a spot is free. */
  keep_leader?: boolean
}

/** What there is to choose in the form of a run. */
export interface RunFormData {
  raids: { id: string; name: string; raid_max_players: number; raid_prices: RaidPrice[] }[]
  boosters: { id: string; name: string }[]
  boosters_rate_bp: number
}

/** What a booster writes to sign up for a run. */
export interface SignupData {
  character_name: string
  character_realm: string
  faction: string
  character_class: string
  spec: string
  killed_bosses: boolean
  note: string
}

export interface MySignup extends Omit<SignupData, 'character_name' | 'character_realm' | 'faction'> {
  /** Null: an admin named them the leader, and they have not written it. */
  character_name: string | null
  character_realm: string | null
  /** Null: they signed up before anybody asked for it, too. */
  faction?: string | null
  status: string
}

/** Somebody who boosts in a run. */
export interface CrewMember {
  booster_id: string
  name: string
  character_name: string | null
  character_realm: string | null
  faction?: string | null
  character_class: string
  spec: string
  role: string
  armor: string
  is_leader: boolean
}

/** The same, for who answers them. */
export interface TableRow extends CrewMember {
  status: string
  killed_bosses: boolean
  note: string
  problem: string | null
  warnings: string[]
  /** Why the leader may not be able to invite them in the game. */
  other_faction?: string | null
  /** Why they do not agree with the report. */
  objection?: string | null
  /** They said it of a report that was corrected since then. */
  objected_before?: boolean
  is_you?: boolean
  /** Why whoever reads it does not put them in the run: what they said of its gold, or wrote that it pays. */
  kept_out?: string | null
  /** And why nobody makes them its leader, if they have a place in it. */
  cannot_lead?: string | null
}

export interface RunCustomer {
  seat_id: string
  character_name: string
  character_realm: string
  faction?: string
  /** As in TableRow, and only for who answers the boosters. */
  other_faction?: string | null
  character_class: string | null
  armor: string | null
  seat: string
  item: string | null
  is_absent?: boolean
  item_result?: string | null
}

/** A seat with its order, reserved or not. Only for the admins of the orders. */
export interface SeatForAdmins extends RunCustomer {
  order_id: string
  order_number: string
  customer: string
  total_gold: number
  /** What arrived: a part of it, if the seat is not reserved. */
  gold_paid: number
  balance_used: number
  is_reserved: boolean
  is_sent: boolean
  no_seat_left: string | null
  /** This gold is of its customer, and has to go back. */
  to_give_back: number
  /** Gold and balance that went back when the run was closed, or since then. */
  returned?: number
  /** Why another admin writes down its gold and gives it back. Null: whoever asks can. */
  another_writes?: string | null
}

/** A run as a booster reads it before they sign up. */
export interface RunForBooster {
  run: RaidRun
  leader: string | null
  /** Only for whoever leads it and for the admins, as `pay.leader`. */
  leader_extra_bp: number | null
  spots_taken: number
  roles: { role: string; filled: number; needed: number | null }[]
  /** Who wears the armor of the run. Null: it has none. */
  armor_filled: number | null
  /** At least: what is sold, and the rest of the seats at the cheapest price. */
  pay: {
    sold: number; seats: number; share: number; leader: number | null
    /** It is closed with all of its seats: until then it is an estimate. */
    is_final?: boolean
  }
  me: MySignup | null
  is_leader: boolean
  /** Only for who answers them. */
  waiting: number | null
}

/** A character that somebody linked. The faction is null if nobody has said it: they can have been linked by an admin. */
export interface LinkedCharacter {
  name: string
  realm: string
  faction?: string | null
}

/** The page of a run for who boosts in it, leads it or manages it. What they may not read is null. */
export interface RunCrew extends RunForBooster {
  my_character: LinkedCharacter | null
  cannot_sign_up: string | null
  /** As in TableRow, of whoever asks: their leader does not put them in it either. */
  kept_out?: string | null
  can_manage: boolean
  can_choose_leader: boolean
  crew: CrewMember[] | null
  customers: RunCustomer[] | null
  table: TableRow[] | null
  seats?: SeatForAdmins[] | null
  /** For who manages it: what they send has it, and it is refused if the run changed since. */
  version?: number | null
  /** Why it cannot start now, without the ones who cannot play any more. */
  cannot_start?: string | null
  /** Payments that nobody has checked: whoever sent them gets no seat if it starts now. */
  unchecked_payments?: number | null
  report?: { bosses_killed: number; bosses_total: number; note: string | null; number: number } | null
  /** Why whoever is signed in does not agree with the report. */
  objection?: string | null
  can_object?: boolean
  /** Only for the admins, once it has its report. */
  closing?: RunClosing | null
  /** For the admins too, as in AdminRun. */
  cannot_cancel?: string | null
  /** Why another admin has to make whoever asks its leader. Null: they can do it. */
  cannot_lead?: string | null
  /** Why its leader or another admin says how it went: what whoever asks gets depends on it. */
  cannot_report?: string | null
}

/** A seat before the run is closed: what goes back of it, and why. */
export interface ClosingSeat {
  seat_id: string
  order_number: string
  customer: string
  character_name: string
  character_realm: string
  seat: string
  item: string | null
  is_absent: boolean
  item_result: string | null
  price: number
  gives_back: number
  why: string
  /** What the report gives back, if a dispute decided another amount before. */
  by_report?: number | null
  objection: string | null
  objected_before?: boolean
  /** What an open one says. */
  dispute: string | null
}

export interface RunClosing {
  seats: ClosingSeat[]
  boosters: {
    booster_id: string; name: string; is_leader: boolean; earns: number; problem: string | null; objection: string | null; objected_before?: boolean
  }[]
  given_back: number
  stays: number
  boosters_part: number
  cannot_close: string | null
}

export interface ReportData {
  version: number
  bosses_killed: number
  bosses_total: number
  note: string
  finished: string[]
  seats: { seat_id: string; came: boolean; item: string | null }[]
}

export type SeatReturns = { seat_id: string; gold: number }[]

export interface LeaderData {
  user_id: string
  /** Not after the report: they have played it. */
  character_class?: string
  spec?: string
  keep: boolean
}

/** What somebody does with the boosters of a run. Every answer is the run as they read it now. */
export const crewApi = {
  list: () => api.get<RunForBooster[]>('/booster/raids'),
  get: (number: string) => api.get<RunCrew>(`/booster/raids/${number}/crew`),
  signUp: (number: string, data: SignupData) => api.put<RunCrew>(`/booster/raids/${number}/signup`, data),
  withdraw: (number: string) => api.post<RunCrew>(`/booster/raids/${number}/withdraw`),
  accept: (number: string, boosterId: string, instead_of?: string) => api.post<RunCrew>(`/booster/raids/${number}/boosters/${boosterId}/accept`, { instead_of }),
  decline: (number: string, boosterId: string) => api.post<RunCrew>(`/booster/raids/${number}/boosters/${boosterId}/decline`),
  changeSpec: (number: string, boosterId: string, spec: string) => api.put<RunCrew>(`/booster/raids/${number}/boosters/${boosterId}/spec`, { spec }),
  chooseLeader: (number: string, data: LeaderData) => api.post<RunCrew>(`/booster/raids/${number}/leader`, data),
  start: (number: string, data: { absent: string[]; payments_seen: number }) => api.post<RunCrew>(`/booster/raids/${number}/start`, data),
  report: (number: string, data: ReportData) => api.put<RunCrew>(`/booster/raids/${number}/report`, data),
  isWrong: (number: string, objection: string) => api.post<RunCrew>(`/booster/raids/${number}/wrong`, { objection }),
  /** What closing it does with these amounts. It saves nothing. */
  closing: (number: string, returns: SeatReturns) => api.post<RunClosing>(`/booster/raids/${number}/closing`, { returns }),
  close: (number: string, data: { version: number; returns: SeatReturns }) => api.post<RunCrew>(`/booster/raids/${number}/close`, data),
  cancel: (number: string, version: number) => api.post<RunCrew>(`/booster/raids/${number}/cancel`, { version }),
  payToo: (number: string, boosterId: string) => api.post<RunCrew>(`/admin/raids/${number}/boosters/${boosterId}/pay`),
}

/** The seat of a customer in a run. */
export const seatsApi = {
  get: (number: string) => api.get<SeatPage>(`/raids/${number}/seat`),
  price: (number: number, choice: SeatChoice) => api.post<SeatPrice>(`/raids/${number}/seat/price`, choice),
  buy: (number: number, data: SeatData) => api.post<{ order_number: string; status: string }>(`/raids/${number}/seat`, data),
  cancel: (number: number) => api.post<SeatPage>(`/raids/${number}/seat/cancel`),
  absent: (number: number) => api.post<SeatPage>(`/raids/${number}/seat/absent`),
  isWrong: (number: number, objection: string) => api.post<SeatPage>(`/raids/${number}/seat/wrong`, { objection }),
}

export const raidsApi = {
  list: (raidId?: string) => api.get<RaidRun[]>('/raids', { params: { service_id: raidId } }),
  get: (number: string) => api.get<RaidRun>(`/raids/${number}`),
  adminList: (ended: boolean) => api.get<{ runs: AdminRun[] }>('/admin/raids', { params: { ended } }),
  form: () => api.get<RunFormData>('/admin/raids/form'),
  schedule: (data: RunData) => api.post<AdminRun>('/admin/raids', data),
  edit: (run: AdminRun, data: RunData) => api.put<AdminRun>(`/admin/raids/${run.number}`, { ...data, version: run.version }),
  move: (run: AdminRun, start_at: string) => api.post<AdminRun>(`/admin/raids/${run.number}/move`, { start_at, version: run.version }),
  cancel: (run: AdminRun) => api.post<AdminRun>(`/admin/raids/${run.number}/cancel`, { version: run.version }),
}
