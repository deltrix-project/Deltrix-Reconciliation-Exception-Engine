import { CASE_STATUS, ROLE, ZONE } from '../api/enums';

function resolveTone(value, tone) {
  if (tone) return tone;
  switch (value) {
    case ZONE.ACCEPT:
    case CASE_STATUS.RESOLVED_MATCHED:
    case CASE_STATUS.RESOLVED_ACCEPTED:
    case ROLE.MANAGER:
    case 'ACTIVE':
    case 'UP':
      return 'success';
    case ZONE.REVIEW:
    case CASE_STATUS.INVESTIGATING:
    case ROLE.REVIEWER:
      return 'warning';
    case ZONE.REJECT:
    case CASE_STATUS.ESCALATED:
    case ROLE.ADMIN:
    case 'DISABLED':
      return 'danger';
    case CASE_STATUS.OPEN:
    case ROLE.PREPARER:
      return 'info';
    default:
      return 'neutral';
  }
}

export function Badge({ value, label, tone }) {
  const resolvedTone = resolveTone(value, tone);
  return <span className={`badge badge--${resolvedTone}`}>{label ?? value}</span>;
}
