import type { PersonSummary } from '../types';

interface Props {
  person: Pick<PersonSummary, 'given_name' | 'surname' | 'sex' | 'photo_url' | 'full_name'>;
  size?: 'sm' | 'md' | 'lg';
}

const SIZE_CLASSES = {
  sm: 'w-9 h-9 text-xs',
  md: 'w-11 h-11 text-sm',
  lg: 'w-20 h-20 text-2xl',
};

export function Avatar({ person, size = 'md' }: Props) {
  const initials =
    ((person.given_name?.[0] || '') + (person.surname?.[0] || '')).toUpperCase() || '?';

  const tone =
    person.sex === 'F'
      ? 'bg-rose-100 text-rose-800 border-rose-200'
      : person.sex === 'M'
        ? 'bg-sky-100 text-sky-800 border-sky-200'
        : 'bg-stone-200 text-stone-700 border-stone-300';

  if (person.photo_url) {
    return (
      <img
        src={person.photo_url}
        alt={person.full_name}
        className={`${SIZE_CLASSES[size]} rounded-full object-cover border border-stoneborder shrink-0 bg-stone-100`}
        loading="lazy"
      />
    );
  }

  return (
    <div
      className={`${SIZE_CLASSES[size]} ${tone} rounded-full border flex items-center justify-center font-serif font-semibold shrink-0 select-none`}
    >
      {initials}
    </div>
  );
}
