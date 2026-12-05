import * as Icons from '@openai/apps-sdk-ui/components/Icon';
import { ComponentProps } from 'react';

type IconName = keyof typeof Icons;
type IconComponentProps = ComponentProps<typeof Icons.Search>;

// Map string icon names to the actual SVG icon components
const iconMap: Record<string, React.ComponentType<IconComponentProps>> = {
  search: Icons.Search,
  chevronDown: Icons.ChevronDown,
  chevronRight: Icons.ChevronRight,
  chevronLeft: Icons.ChevronLeft,
  arrowDown: Icons.ArrowDown,
  arrowUp: Icons.ArrowUp,
  arrowLeft: Icons.ArrowLeft,
  arrowRight: Icons.ArrowRight,
  x: Icons.X,
  check: Icons.Check,
  share: Icons.Share,
  'share-2': Icons.Share,
  star: Icons.Star,
  clock: Icons.Clock,
  users: Icons.Users,
  bookOpen: Icons.BookOpen,
  filter: Icons.Filter,
  spin: Icons.Spin,
  alertCircle: Icons.ExclamationMarkCircle,
  info: Icons.Info,
  externalLink: Icons.ExternalLink,
  'external-link': Icons.ExternalLink,
  download: Icons.Download,
  copy: Icons.Copy,
  edit: Icons.Edit,
  trash: Icons.Trash,
  'trash-2': Icons.Trash,
  plus: Icons.Plus,
  minus: Icons.Minus,
  heart: Icons.Heart,
  home: Icons.Home,
  settings: Icons.Settings,
  menu: Icons.Menu,
  sun: Icons.Sun,
  moon: Icons.Moon,
};

export interface IconProps extends Omit<IconComponentProps, 'name' | 'size'> {
  name: string;
  size?: number;
}

export function Icon({ name, size = 24, className = '', style, ...props }: IconProps) {
  const IconComponent = iconMap[name];
  if (!IconComponent) {
    console.warn(`Icon "${name}" not found in @openai/apps-sdk-ui`);
    return <span className={className} style={{ ...style, width: size, height: size }} />;
  }

  return (
    <IconComponent
      width={size}
      height={size}
      className={className}
      style={{ ...style, width: size, height: size }}
      {...props}
    />
  );
}

// Export specific icons for convenience
export const Search = Icons.Search;
export const ChevronDown = Icons.ChevronDown;
export const ChevronRight = Icons.ChevronRight;
export const ChevronLeft = Icons.ChevronLeft;
export const ArrowDown = Icons.ArrowDown;
export const ArrowUp = Icons.ArrowUp;
export const ArrowLeft = Icons.ArrowLeft;
export const ArrowRight = Icons.ArrowRight;
export const X = Icons.X;
export const Check = Icons.Check;
export const Share = Icons.Share;
export const Star = Icons.Star;
export const Clock = Icons.Clock;
export const Users = Icons.Users;
export const BookOpen = Icons.BookOpen;
export const Filter = Icons.Filter;
export const Spin = Icons.Spin;
export const ExclamationMarkCircle = Icons.ExclamationMarkCircle;
export const Info = Icons.Info;
export const ExternalLink = Icons.ExternalLink;
export const Download = Icons.Download;
export const Copy = Icons.Copy;
export const Edit = Icons.Edit;
export const Trash = Icons.Trash;
export const Plus = Icons.Plus;
export const Minus = Icons.Minus;
export const Heart = Icons.Heart;
export const Home = Icons.Home;
export const Settings = Icons.Settings;
export const Menu = Icons.Menu;
export const Sun = Icons.Sun;
export const Moon = Icons.Moon;