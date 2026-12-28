# Engineering rules

- Preserve Django 5.2 authentication, CSRF protection, the attendance camera scanner in `templates/attendance/desk.html`, and payment QR / WhiteNoise static serving.
- Keep edits limited to the requested feature. When models change, include clean Django migrations.
- For frontend, 3D, and motion work, use Three.js, GSAP with ScrollTrigger, Swiper.js, and the existing Tailwind/Flowbite dark-mode patterns through CDNs or verified static assets. Do not clone unverified third-party UI repositories into the app.
- Animate primarily `transform` and `opacity`. Honor `prefers-reduced-motion` and reduce heavy 3D work on low-end mobile devices.
- Give every image and video a durable fallback, such as a `static/` asset, Supabase Storage, or a YouTube embed. Do not rely on Render's ephemeral `media/` storage.
- Require authentication and role/staff checks on all admin, CMS, and scanner routes.
- Never render user-supplied or CMS content with raw unescaped HTML (`|safe`, `mark_safe`). Validate URLs; permit only `https://` or safe relative paths.
- Use ORM parameterization. Never hardcode secrets or commit `.env` files.
- Keep production settings safe: `DEBUG` off, and correct `ALLOWED_HOSTS` and `CSRF_TRUSTED_ORIGINS`.
