import { clsx } from "./clsx";

const colors: Record<string, string> = {
  gray: "bg-slate-100 text-slate-700",
  green: "bg-green-100 text-green-700",
  red: "bg-red-100 text-red-700",
  blue: "bg-blue-100 text-blue-700",
  amber: "bg-amber-100 text-amber-700",
  purple: "bg-purple-100 text-purple-700",
};

export function Badge({
  children,
  color = "gray",
  className,
}: {
  children: React.ReactNode;
  color?: keyof typeof colors;
  className?: string;
}) {
  return (
    <span
      className={clsx(
        "inline-flex items-center rounded-full px-2 py-0.5 text-xs font-medium",
        colors[color],
        className,
      )}
    >
      {children}
    </span>
  );
}

export function statusColor(status: string): keyof typeof colors {
  switch (status) {
    case "shortlisted":
    case "sent":
    case "replied":
      return "green";
    case "ignored":
    case "rejected":
    case "bounced":
      return "red";
    case "queued":
    case "scored":
      return "blue";
    case "applied":
      return "purple";
    default:
      return "gray";
  }
}
