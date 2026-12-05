// Re-export @openai/apps-sdk-ui with local replacements for missing components
// This fixes the broken exports in the published package

// Export all available components from the official package
// Note: These import paths are as specified in the package's exports field
export { Alert } from '@openai/apps-sdk-ui/components/Alert';
export { AppsSDKUIProvider } from '@openai/apps-sdk-ui/components/AppsSDKUIProvider';
export { Avatar } from '@openai/apps-sdk-ui/components/Avatar';
export { Badge } from '@openai/apps-sdk-ui/components/Badge';
export { Button, ButtonLink, CopyButton } from '@openai/apps-sdk-ui/components/Button';
export { Checkbox } from '@openai/apps-sdk-ui/components/Checkbox';
export { CodeBlock, CodeBlockBase } from '@openai/apps-sdk-ui/components/CodeBlock';
export { DatePicker } from '@openai/apps-sdk-ui/components/DatePicker';
export { DateRangePicker } from '@openai/apps-sdk-ui/components/DateRangePicker';
export { EmptyMessage } from '@openai/apps-sdk-ui/components/EmptyMessage';
// Local Icon wrapper that works with the official Icon components
export { Icon, Search, ChevronDown, ChevronRight, ChevronLeft, ArrowDown, ArrowUp, ArrowLeft, ArrowRight, X, Check, Share, Star, Clock, Users, BookOpen, Filter, Spin, ExclamationMarkCircle, Info, ExternalLink, Download, Copy, Edit, Trash, Plus, Minus, Heart, Home, Settings, Menu as MenuIcon, Sun, Moon } from '../components/ui/Icon';
export { Image } from '@openai/apps-sdk-ui/components/Image';
export { CircularProgress, LoadingDots, LoadingIndicator } from '@openai/apps-sdk-ui/components/Indicator';
export { Input } from '@openai/apps-sdk-ui/components/Input';
export { Markdown } from '@openai/apps-sdk-ui/components/Markdown';
export { Popover } from '@openai/apps-sdk-ui/components/Popover';
export { RadioGroup } from '@openai/apps-sdk-ui/components/RadioGroup';
export { SegmentedControl } from '@openai/apps-sdk-ui/components/SegmentedControl';
export { Select } from '@openai/apps-sdk-ui/components/Select';
export { SelectControl } from '@openai/apps-sdk-ui/components/SelectControl';
export { ShimmerText } from '@openai/apps-sdk-ui/components/ShimmerText';
export { Slider } from '@openai/apps-sdk-ui/components/Slider';
export { Switch } from '@openai/apps-sdk-ui/components/Switch';
export { TagInput } from '@openai/apps-sdk-ui/components/TagInput';
export { TextLink } from '@openai/apps-sdk-ui/components/TextLink';
export { Textarea } from '@openai/apps-sdk-ui/components/Textarea';
export { Tooltip } from '@openai/apps-sdk-ui/components/Tooltip';
export { Animate, AnimateLayout, AnimateLayoutGroup, SlotTransitionGroup, TransitionGroup } from '@openai/apps-sdk-ui/components/Transition';

// Re-export our local replacements for missing components
// (components that are NOT in the official package but our code uses)
export { Card, CardHeader, CardTitle, CardDescription, CardContent } from '../components/ui/Card';
export { Flex } from '../components/ui/Flex';
export { Table, TableHeader, TableBody, TableRow, TableCell, TableHead } from '../components/ui/Table';
export { Skeleton, SkeletonText } from '../components/ui/Skeleton';
export { Separator } from '../components/ui/Separator';
export { Text } from '../components/ui/Text';
export { Toast, ToastProvider, Toaster } from '../components/ui/Toast';

// Re-export CSS - use the package's official css export (using the export path)
// The package exports "./css": "./dist/es/styles/index.css"
import '@openai/apps-sdk-ui/css';