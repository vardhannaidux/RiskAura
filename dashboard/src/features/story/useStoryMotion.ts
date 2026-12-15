import { gsap } from "gsap";
import { ScrollTrigger } from "gsap/ScrollTrigger";
import Lenis from "lenis";
import { type RefObject, useLayoutEffect } from "react";
import { prefersReducedMotion } from "@/lib/motion";

gsap.registerPlugin(ScrollTrigger);

/**
 * Motion for the long-form story pages (About, and the public landing at /login): Lenis smooth scrolling
 * synced to GSAP's ticker, plus every scroll-triggered effect, keyed off data-* attributes inside `root`.
 * Reduced motion: nothing runs and the page is static, fully visible.
 */
export function useStoryMotion(root: RefObject<HTMLElement>) {
useLayoutEffect(() => {
  // Under reduced motion the page is simply static: no smooth scroll, no tweens, everything visible.
  if (!root.current || prefersReducedMotion()) return;

  window.scrollTo(0, 0);
  const lenis = new Lenis({ lerp: 0.09, smoothWheel: true });
  lenis.on("scroll", ScrollTrigger.update);
  const tick = (t: number) => lenis.raf(t * 1000);
  gsap.ticker.add(tick);
  gsap.ticker.lagSmoothing(0);

  const ctx = gsap.context(() => {
    // hero: words rise in, logo scales up, then the hero drifts and fades as you scroll away
    gsap.from("[data-word]", { yPercent: 110, opacity: 0, duration: 0.8, ease: "power4.out", stagger: 0.06 });
    gsap.from("[data-hero-fade]", { y: 16, opacity: 0, duration: 0.7, delay: 0.35, ease: "power3.out", stagger: 0.08 });
    gsap.from("[data-hero-logo]", { scale: 0.6, opacity: 0, rotate: -20, duration: 1.1, ease: "expo.out" });
    gsap.to("[data-hero-inner]", { yPercent: -18, opacity: 0.2, ease: "none", scrollTrigger: { trigger: "[data-hero]", start: "top top", end: "bottom top", scrub: true } });

    // stats count up once visible
    gsap.utils.toArray<HTMLElement>("[data-count]").forEach((el) => {
      const end = Number(el.dataset.count);
      const o = { v: 0 };
      gsap.to(o, { v: end, duration: 1.4, ease: "power2.out", onUpdate: () => { el.textContent = String(Math.round(o.v)); },
        scrollTrigger: { trigger: el, start: "top bottom", once: true } });
    });

    // pipeline: the line draws with scroll, a packet rides it and each stage lights up as it passes
    gsap.fromTo("[data-line]", { scaleY: 0 }, { scaleY: 1, ease: "none", scrollTrigger: { trigger: "[data-pipeline]", start: "top 65%", end: "bottom 60%", scrub: 0.6 } });
    gsap.fromTo("[data-packet]", { top: "0%" }, { top: "100%", ease: "none", scrollTrigger: { trigger: "[data-pipeline]", start: "top 65%", end: "bottom 60%", scrub: 0.6 } });
    gsap.utils.toArray<HTMLElement>("[data-stage]").forEach((el) => {
      gsap.from(el, { x: 40, opacity: 0, duration: 0.6, ease: "power3.out", scrollTrigger: { trigger: el, start: "top 82%", once: true } });
      ScrollTrigger.create({ trigger: el, start: "top 62%", end: "bottom 62%", toggleClass: { targets: el, className: "is-active" } });
    });

    // engine rows: the image frame unmasks, the illustration parallaxes inside it, copy slides in
    gsap.utils.toArray<HTMLElement>("[data-row]").forEach((row) => {
      const frame = row.querySelector("[data-frame]");
      const art = row.querySelector("[data-art]");
      const copy = row.querySelectorAll("[data-copy]");
      gsap.fromTo(frame, { clipPath: "inset(18% 18% 18% 18% round 28px)", scale: 0.92 },
        { clipPath: "inset(0% 0% 0% 0% round 20px)", scale: 1, ease: "power2.out", scrollTrigger: { trigger: row, start: "top 85%", end: "top 40%", scrub: 0.8 } });
      gsap.fromTo(art, { yPercent: 12, rotate: -3 }, { yPercent: -12, rotate: 3, ease: "none", scrollTrigger: { trigger: row, start: "top bottom", end: "bottom top", scrub: true } });
      gsap.from(copy, { y: 30, opacity: 0, duration: 0.7, ease: "power3.out", stagger: 0.08, scrollTrigger: { trigger: row, start: "top 75%", once: true } });
    });

    const rise = (sel: string, trigger: string, stagger = 0.06) =>
      gsap.from(sel, { y: 28, opacity: 0, duration: 0.65, ease: "power3.out", stagger, scrollTrigger: { trigger, start: "top 78%", once: true } });
    rise("[data-why-item]", "[data-why]", 0.1);
    rise("[data-pattern]", "[data-patterns]", 0.05);
    rise("[data-role]", "[data-roles]", 0.1);
    rise("[data-tour-item]", "[data-tour]", 0.04);
    rise("[data-faq-item]", "[data-faq]", 0.06);
    gsap.from("[data-bar]", { scaleX: 0, duration: 1.1, ease: "power3.out", stagger: 0.12, scrollTrigger: { trigger: "[data-decision]", start: "top 60%", once: true } });

    gsap.from("[data-reveal]", { y: 30, opacity: 0, duration: 0.7, ease: "power3.out", stagger: 0.1, scrollTrigger: { trigger: "[data-guarantees]", start: "top 80%", once: true } });
    gsap.from("[data-cta]", { scale: 0.94, opacity: 0, duration: 0.9, ease: "expo.out", scrollTrigger: { trigger: "[data-cta]", start: "top 85%", once: true } });
  }, root);

  const refresh = window.setTimeout(() => ScrollTrigger.refresh(), 600);
  return () => {
    window.clearTimeout(refresh);
    ctx.revert();
    gsap.ticker.remove(tick);
    lenis.destroy();
  };
}, [root]);
}
