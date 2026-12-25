import { useLayoutEffect, useRef, type ComponentProps } from "react";
import { bindMedia } from "../../../agent/pfa/assets/ui/media.js";
import "../../../agent/pfa/assets/ui/media.css";

function useTransport() {
  const frame = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => bindMedia(frame.current!.querySelector<HTMLMediaElement>("video,audio")!), []);
  return frame;
}

export function Video({ cover, ...props }: Omit<ComponentProps<"video">, "controls"> & { cover?: boolean }) {
  return <div className="media-frame" data-cover={cover || undefined} ref={useTransport()}>
    <video {...props} />
  </div>;
}

export function AudioPlayer(props: Omit<ComponentProps<"audio">, "controls">) {
  return <div className="media-frame" ref={useTransport()}><audio {...props} /></div>;
}
