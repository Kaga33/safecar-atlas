import type { SVGProps } from 'react';

type IconProps = SVGProps<SVGSVGElement>;

const baseProps: IconProps = {
  fill: 'none',
  stroke: 'currentColor',
  strokeWidth: 1.5,
  strokeLinecap: 'square',
  strokeLinejoin: 'miter',
  'aria-hidden': true,
};

export function ShieldIcon({ className = 'w-5 h-5', ...rest }: IconProps) {
  return (
    <svg viewBox="0 0 24 24" className={className} {...baseProps} {...rest}>
      <path d="M12 2.5L4 5.5v6.2c0 5.1 3.4 9.5 8 10.8 4.6-1.3 8-5.7 8-10.8V5.5l-8-3z" />
      <path d="M8.75 12l2.25 2.25 4.5-4.5" />
    </svg>
  );
}

export function SearchIcon({ className = 'w-4 h-4', ...rest }: IconProps) {
  return (
    <svg viewBox="0 0 24 24" className={className} {...baseProps} {...rest}>
      <circle cx="10.5" cy="10.5" r="6.5" />
      <path d="M15.5 15.5L20.5 20.5" />
    </svg>
  );
}

export function FilterIcon({ className = 'w-4 h-4', ...rest }: IconProps) {
  return (
    <svg viewBox="0 0 24 24" className={className} {...baseProps} {...rest}>
      <path d="M3 5h18M6 12h12M10 19h4" />
    </svg>
  );
}

export function CloseIcon({ className = 'w-4 h-4', ...rest }: IconProps) {
  return (
    <svg viewBox="0 0 24 24" className={className} {...baseProps} {...rest}>
      <path d="M6 6l12 12M18 6L6 18" />
    </svg>
  );
}

export function CheckIcon({ className = 'w-4 h-4', ...rest }: IconProps) {
  return (
    <svg viewBox="0 0 24 24" className={className} {...baseProps} {...rest}>
      <path d="M5 12.5l4.5 4.5L19 7.5" />
    </svg>
  );
}

export function CompareIcon({ className = 'w-4 h-4', ...rest }: IconProps) {
  return (
    <svg viewBox="0 0 24 24" className={className} {...baseProps} {...rest}>
      <path d="M4 5h6v14H4zM14 5h6v14h-6zM10 12h4" />
    </svg>
  );
}

export function ExternalLinkIcon({ className = 'w-4 h-4', ...rest }: IconProps) {
  return (
    <svg viewBox="0 0 24 24" className={className} {...baseProps} {...rest}>
      <path d="M14 4h6v6M20 4L10 14M18 14v6H4V6h6" />
    </svg>
  );
}

export function AlertIcon({ className = 'w-4 h-4', ...rest }: IconProps) {
  return (
    <svg viewBox="0 0 24 24" className={className} {...baseProps} {...rest}>
      <path d="M12 3.5L2.5 20h19L12 3.5z" />
      <path d="M12 10v4.5M12 17.2v.3" />
    </svg>
  );
}

export function ReportIcon({ className = 'w-4 h-4', ...rest }: IconProps) {
  return (
    <svg viewBox="0 0 24 24" className={className} {...baseProps} {...rest}>
      <path d="M5 2h9l5 5v15H5zM14 2v6h5M8 12h8M8 16h5" />
    </svg>
  );
}

export function InfoIcon({ className = 'w-4 h-4', ...rest }: IconProps) {
  return (
    <svg viewBox="0 0 24 24" className={className} {...baseProps} {...rest}>
      <rect x="3" y="3" width="18" height="18" />
      <path d="M12 10.5v6M12 7.5v.3" />
    </svg>
  );
}

export function ResetIcon({ className = 'w-4 h-4', ...rest }: IconProps) {
  return (
    <svg viewBox="0 0 24 24" className={className} {...baseProps} {...rest}>
      <path d="M4 12a8 8 0 1 0 2.3-5.6L4 8.7" />
      <path d="M4 4v4.7h4.7" />
    </svg>
  );
}

export function ArrowRightIcon({ className = 'w-4 h-4', ...rest }: IconProps) {
  return (
    <svg viewBox="0 0 24 24" className={className} {...baseProps} {...rest}>
      <path d="M5 12h14M13.5 6.5L19 12l-5.5 5.5" />
    </svg>
  );
}

export function ChevronDownIcon({ className = 'w-4 h-4', ...rest }: IconProps) {
  return (
    <svg viewBox="0 0 24 24" className={className} {...baseProps} {...rest}>
      <path d="M6 9l6 6 6-6" />
    </svg>
  );
}

export function ShareIcon({ className = 'w-4 h-4', ...rest }: IconProps) {
  return (
    <svg viewBox="0 0 24 24" className={className} {...baseProps} {...rest}>
      <circle cx="17.5" cy="5.5" r="2.5" />
      <circle cx="6.5" cy="12" r="2.5" />
      <circle cx="17.5" cy="18.5" r="2.5" />
      <path d="M8.7 10.7l6.6-3.9M8.7 13.3l6.6 3.9" />
    </svg>
  );
}

export function PlusSquareIcon({ className = 'w-4 h-4', ...rest }: IconProps) {
  return (
    <svg viewBox="0 0 24 24" className={className} {...baseProps} {...rest}>
      <rect x="3" y="3" width="18" height="18" />
      <path d="M12 8v8M8 12h8" />
    </svg>
  );
}

export function SeatbeltIcon({ className = 'w-4 h-4', ...rest }: IconProps) {
  return (
    <svg viewBox="0 0 24 24" className={className} {...baseProps} {...rest}>
      <path d="M4 19L19 4" />
      <path d="M7.5 19.5L20 7" />
      <rect x="9" y="9" width="6" height="6" />
    </svg>
  );
}
