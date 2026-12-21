/** React binding for the replay controller core. */

import { useEffect, useRef } from "react";

import { apiErrorMessage } from "../api/client";
import { useSessionStore } from "../store/sessionStore";
import type { CandleFeed } from "./useCandleFeed";
import { createReplayCore, type ReplayCoreApi } from "./replayControllerCore";

export type { ReplayCoreApi as ReplayController } from "./replayControllerCore";

export function useReplayController(feed: CandleFeed): ReplayCoreApi {
  const feedRef = useRef(feed);
  feedRef.current = feed;
  const coreRef = useRef<ReplayCoreApi | null>(null);

  if (coreRef.current === null) {
    coreRef.current = createReplayCore({
      step: (n, unit) => feedRef.current.step(n, unit),
      jump: (toTs) => feedRef.current.jump(toTs),
      play: () => feedRef.current.play(),
      pause: () => feedRef.current.pause(),
      setSpeed: (barsPerSec) => feedRef.current.setSpeed(barsPerSec),
      getState: () => {
        const state = useSessionStore.getState();
        return {
          sessionId: state.sessionId,
          playing: state.playing,
          speed: state.speed,
          finished: state.finished,
          loading: state.loading,
        };
      },
      onInFlight: (value) => useSessionStore.getState().setInFlight(value),
      onError: (error) => useSessionStore.getState().setError(apiErrorMessage(error)),
    });
  }

  useEffect(() => {
    const core = coreRef.current;
    return () => core?.dispose();
  }, []);

  return coreRef.current;
}
