import { formatDate } from "@/lib/format";
import { DELIVERY_STEPS, STATUS_LABELS } from "@/lib/orders";
import type { Order, OrderStatus, OrderStatusEvent } from "@/lib/types";

const timeFormat = new Intl.DateTimeFormat("en-IN", { hour: "numeric", minute: "2-digit" });

function when(event: OrderStatusEvent) {
  return `${formatDate(event.created_at)}, ${timeFormat.format(new Date(event.created_at))}`;
}

/** The delivery steps, ticked off as the order moves along, with any notes from the store. */
export default function OrderTracking({ order }: { order: Pick<Order, "status" | "history"> }) {
  const reached = new Map<OrderStatus, OrderStatusEvent>();
  for (const event of order.history) reached.set(event.to_status, event);

  // A cancelled order shows the steps it got through, then the cancellation.
  const steps: OrderStatus[] =
    order.status === "cancelled"
      ? [...DELIVERY_STEPS.filter((step) => reached.has(step)), "cancelled"]
      : DELIVERY_STEPS;

  return (
    <section
      aria-labelledby="tracking-heading"
      className="rounded-xl border border-slate-200 bg-white p-6"
    >
      <h2 id="tracking-heading" className="text-lg font-semibold">
        Tracking
      </h2>
      <ol className="mt-4 space-y-0">
        {steps.map((step, index) => {
          const event = reached.get(step);
          const isCurrent = step === order.status;
          const isLast = index === steps.length - 1;
          const dot = !event
            ? "border-slate-300 bg-white"
            : step === "cancelled"
              ? "border-red-600 bg-red-600"
              : "border-accent bg-accent";
          return (
            <li
              key={step}
              aria-current={isCurrent ? "step" : undefined}
              className="relative flex gap-4 pb-5 last:pb-0"
            >
              {!isLast && (
                <span
                  aria-hidden="true"
                  className={`absolute top-5 left-[0.4375rem] h-full w-0.5 ${
                    reached.has(steps[index + 1]) ? "bg-accent" : "bg-slate-200"
                  }`}
                />
              )}
              <span
                aria-hidden="true"
                className={`relative mt-1 h-4 w-4 shrink-0 rounded-full border-2 ${dot}`}
              />
              <div className="text-sm">
                <p className={event ? "font-medium" : "text-slate-500"}>
                  {STATUS_LABELS[step]}
                  {isCurrent && <span className="sr-only"> (current status)</span>}
                  {!event && <span className="sr-only"> (not yet)</span>}
                </p>
                {event && <p className="text-slate-600">{when(event)}</p>}
                {event?.note && <p className="text-slate-700">{event.note}</p>}
              </div>
            </li>
          );
        })}
      </ol>
    </section>
  );
}
