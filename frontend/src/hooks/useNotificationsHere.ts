import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useAuth } from '../context/AuthContext'
import { notificationsHere, subscribeToPush, unsubscribeFromPush } from '../services/pushNotifications'

const DISMISSED = 'notification-prompt-dismissed', WEEK = 7 * 24 * 60 * 60 * 1000

/** They said no, or they have chosen by themselves: the box that offers the notifications waits a week. */
export const waitToOffer = () => localStorage.setItem(DISMISSED, new Date().toISOString())
export const isTooSoonToOffer = () => Date.now() - Date.parse(localStorage.getItem(DISMISSED) ?? '') < WEEK

/** The notifications of this browser, for the box that offers them and for Settings, which turns them on and off. `turn` gives false if it could
 *  not be done, or if they said no to the browser. `isTooSoon` is isTooSoonToOffer, read again after each of them: the box can be there already. */
export function useNotificationsHere() {
  const { isAuthenticated } = useAuth()
  const queryClient = useQueryClient()
  const { data } = useQuery({
    queryKey: ['notifications-here'], staleTime: 0, enabled: isAuthenticated,
    queryFn: async () => ({ state: await notificationsHere(), isTooSoon: isTooSoonToOffer() }),
  })
  const turn = useMutation({
    mutationFn: (on: boolean) => (on ? subscribeToPush() : unsubscribeFromPush()),
    onSettled: () => {
      waitToOffer()
      return queryClient.invalidateQueries({ queryKey: ['notifications-here'] })
    },
  })
  return { state: data?.state, isTooSoon: data?.isTooSoon, turn }
}
