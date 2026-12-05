/// <reference types="vite/client" />

declare module '@openai/apps-sdk-ui' {
  export const AppsSDKUIProvider: React.ComponentType<{ children: React.ReactNode }>;

  export const Card: React.ComponentType<any>;
  export const CardContent: React.ComponentType<any>;
  export const CardHeader: React.ComponentType<any>;
  export const CardTitle: React.ComponentType<any>;
  export const CardDescription: React.ComponentType<any>;
  export const Button: React.ComponentType<any>;
  export const Badge: React.ComponentType<any>;
  export const Flex: React.ComponentType<any>;
  export const Text: React.ComponentType<any>;
  export const Icon: React.ComponentType<any>;
  export const Toast: React.ComponentType<any>;
  export const ToastProvider: React.ComponentType<any>;
  export const Toaster: React.ComponentType<any>;
  export const Input: React.ComponentType<any>;
  export const Select: React.ComponentType<any>;
  export const SelectTrigger: React.ComponentType<any>;
  export const SelectValue: React.ComponentType<any>;
  export const SelectContent: React.ComponentType<any>;
  export const SelectItem: React.ComponentType<any>;
  export const Skeleton: React.ComponentType<any>;
  export const Separator: React.ComponentType<any>;
  export const Table: React.ComponentType<any>;
  export const TableHeader: React.ComponentType<any>;
  export const TableBody: React.ComponentType<any>;
  export const TableRow: React.ComponentType<any>;
  export const TableCell: React.ComponentType<any>;
  export const TableHead: React.ComponentType<any>;
  export const Checkbox: React.ComponentType<any>;
  export const Avatar: React.ComponentType<any>;
  export const Image: React.ComponentType<any>;
  export const Alert: React.ComponentType<any>;

  // CSS import
  const css: string;
  export default css;
}

declare module '@openai/apps-sdk-ui/styles/index.css' {
  const content: string;
  export default content;
}