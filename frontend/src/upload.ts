import { createContext, useContext } from 'react'

export const PendingUpload = createContext<{
  file: File | null
  setFile: (file: File | null) => void
}>({ file: null, setFile: () => {} })

export const usePendingUpload = () => useContext(PendingUpload)
