import { Suspense, lazy, useEffect, useState } from "react";
import { Home } from "./components/Home";
import { Replay } from "./components/Replay";
import { CameraBubble } from "./components/CameraBubble";

// LiveKit is most of the bundle: load it only when a call starts.
const LiveCall = lazy(() => import("./components/LiveCall").then((m) => ({ default: m.LiveCall })));

function useHash() {
  const [hash, setHash] = useState(window.location.hash);
  useEffect(() => {
    const on = () => setHash(window.location.hash);
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);
  return hash.replace(/^#\/?/, "");
}

function Page({ route }: { route: string }) {
  if (route === "call") return <Suspense fallback={null}><LiveCall /></Suspense>;
  const replay = route.match(/^replay\/([0-9a-f]+)$/);
  if (replay) return <Replay key={replay[1]} id={replay[1]} />;
  return <Home />;
}

export default function App() {
  const route = useHash();
  return (
    <>
      <Page route={route} />
      <CameraBubble />
    </>
  );
}
