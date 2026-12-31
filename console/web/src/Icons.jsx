// Small line drawings. They sit beside words, so screen readers skip them.

const SHAPES = {
  file: "M5 2.5h6l4 4v11H5zM11 2.5v4h4",
  email: "M2.5 5h15v10.5h-15zM2.5 5.5l7.5 6 7.5-6",
  person:
    "M10 10a3.2 3.2 0 1 0 0-6.4A3.2 3.2 0 0 0 10 10zM3.8 17c.6-3.2 3-4.8 6.2-4.8s5.6 1.6 6.2 4.8",
  sent: "M17.5 2.5l-15 6 5.5 2.7M17.5 2.5l-5 15-4.5-6.3M17.5 2.5L8 11.2",
  pass: "M4.5 10.5l3.6 3.6 7.4-8",
  ask: "M10 4.5v7M10 15v.2",
};

export default function Icon({ name }) {
  return (
    <svg className="icon" viewBox="0 0 20 20" aria-hidden="true">
      <path d={SHAPES[name]} />
    </svg>
  );
}

// A line that is stopped by a barrier. The checks in a result are drawn the same way.
export function Logo() {
  return (
    <svg className="logo" viewBox="0 0 24 24" aria-hidden="true">
      <path d="M1 12h12" strokeWidth="3" />
      <path d="M17 3v18" strokeWidth="5" />
    </svg>
  );
}
