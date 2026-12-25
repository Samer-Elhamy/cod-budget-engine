import { httpApi } from "./client"
import { mockApi } from "./mockApi"

export const api =
  import.meta.env.VITE_MOCK === "1" ? mockApi : httpApi

export * from "./types"