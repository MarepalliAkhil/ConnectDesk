/// <reference types="vite/client" />

/** wss:// origin of the Render backend, derived from vercel.json at build time ('' until deployed). */
declare const __RENDER_WS_ORIGIN__: string;
/** '/about/me.webp' when the file exists at build time, else ''. */
declare const __ABOUT_PHOTO__: string;
/** '/about/resume.pdf' when the file exists at build time, else ''. */
declare const __ABOUT_RESUME__: string;
