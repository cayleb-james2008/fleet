declare module "electron" {
  export class WebContentsView {
    readonly webContents: {
      on(event: string, listener: (...args: any[]) => void): void;
      loadURL(url: string): Promise<void>;
      close(): void;
    };
  }
}

declare module "node:child_process" {
  export function spawn(command: string, args?: readonly string[], options?: any): any;
  export function spawnSync(command: string, args?: readonly string[], options?: any): { status: number | null; stdout: string };
}

declare module "node:fs" {
  export function existsSync(path: string): boolean;
  export function mkdirSync(path: string, options?: any): void;
  export function readFileSync(path: string, encoding: string): string;
  export function realpathSync(path: string): string;
  export function renameSync(oldPath: string, newPath: string): void;
  export function unlinkSync(path: string): void;
  export function writeFileSync(path: string, data: string): void;
}

declare module "node:os" {
  export function homedir(): string;
}

declare module "node:path" {
  export function dirname(p: string): string;
  export function join(...paths: string[]): string;
}

declare module "node:url" {
  export function fileURLToPath(url: string | URL): string;
}

declare const require: ((id: string) => any) | undefined;
declare const process: {
  cwd(): string;
  pid: number;
  kill(pid: number, signal?: string | number): boolean | void;
  exit?(code?: number): never;
  env: Record<string, string | undefined>;
};