import { useEffect } from 'react'

interface Notification {
  id: string
  type: 'info' | 'success' | 'warning'
  title: string
  message: string
  timestamp: Date
}

interface NotificationToastProps {
  notifications: Notification[]
  onClose: (id: string) => void
}

const typeStyles = {
  info: {
    bg: 'bg-blue-500/20',
    border: 'border-blue-500',
    icon: 'ℹ️',
  },
  success: {
    bg: 'bg-green-500/20',
    border: 'border-green-500',
    icon: '✅',
  },
  warning: {
    bg: 'bg-yellow-500/20',
    border: 'border-yellow-500',
    icon: '⚠️',
  },
}

function NotificationToast({ notifications, onClose }: NotificationToastProps) {
  return (
    <div className="fixed top-4 right-4 z-50 space-y-2 max-w-sm">
      {notifications.map((notification) => (
        <NotificationItem
          key={notification.id}
          notification={notification}
          onClose={() => onClose(notification.id)}
        />
      ))}
    </div>
  )
}

function NotificationItem({
  notification,
  onClose,
}: {
  notification: Notification
  onClose: () => void
}) {
  const style = typeStyles[notification.type]

  useEffect(() => {
    const timer = setTimeout(onClose, 5000)
    return () => clearTimeout(timer)
  }, [onClose])

  return (
    <div
      className={`${style.bg} border ${style.border} rounded-lg p-4 shadow-lg animate-slide-in`}
    >
      <div className="flex items-start space-x-3">
        <span className="text-xl">{style.icon}</span>
        <div className="flex-1">
          <div className="font-bold text-white">{notification.title}</div>
          <p className="text-sm text-gray-300">{notification.message}</p>
        </div>
        <button
          onClick={onClose}
          className="text-gray-400 hover:text-white"
        >
          ✕
        </button>
      </div>
    </div>
  )
}

export default NotificationToast
