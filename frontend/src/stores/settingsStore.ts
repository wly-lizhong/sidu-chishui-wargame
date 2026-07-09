/**
 * settingsStore —— 本地设置（M1）：新手模式开关 + 演出速度。
 * 研究模式在 Settings 页显示但禁用（公开版无领袖实时 LLM，conventions §8-2）。
 */
import { create } from 'zustand'

const KEY = 'sdcs_settings_v1'

interface PersistedSettings {
  noviceMode: boolean
  theaterSpeed: number
}

function load(): PersistedSettings {
  try {
    const raw = localStorage.getItem(KEY)
    if (raw) {
      const v = JSON.parse(raw) as Partial<PersistedSettings>
      return {
        noviceMode: v.noviceMode === true,
        theaterSpeed: typeof v.theaterSpeed === 'number' ? v.theaterSpeed : 1,
      }
    }
  } catch {
    /* ignore */
  }
  return { noviceMode: false, theaterSpeed: 1 }
}

function save(s: PersistedSettings): void {
  try {
    localStorage.setItem(KEY, JSON.stringify(s))
  } catch {
    /* ignore */
  }
}

export interface SettingsStoreState extends PersistedSettings {
  setNoviceMode: (v: boolean) => void
  setTheaterSpeed: (v: number) => void
}

export const useSettingsStore = create<SettingsStoreState>()((set, get) => ({
  ...load(),
  setNoviceMode: (v) => {
    set({ noviceMode: v })
    save({ noviceMode: v, theaterSpeed: get().theaterSpeed })
  },
  setTheaterSpeed: (v) => {
    set({ theaterSpeed: v })
    save({ noviceMode: get().noviceMode, theaterSpeed: v })
  },
}))
