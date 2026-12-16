import React from 'react';
import { motion } from 'framer-motion';

export type BotMood = 'idle' | 'scanning' | 'coding' | 'happy' | 'alert';

interface Props {
  mood?: BotMood;
  size?: number;
}

/** Minimalist geometric SVG mini-robot companion ("CleanBot") crafted for crisp light-mode projection. */
export const CleanBotMascot: React.FC<Props> = ({ mood = 'idle', size = 56 }) => {
  const accent =
    mood === 'alert'
      ? '#E11D48'
      : mood === 'happy'
      ? '#059669'
      : mood === 'coding'
      ? '#4F46E5'
      : '#0284C7';
  const cheek = mood === 'alert' ? '#FECDD3' : mood === 'happy' ? '#A7F3D0' : '#BAE6FD';

  return (
    <motion.div
      animate={{ y: mood === 'happy' ? [0, -5, 0] : [0, -2.5, 0] }}
      transition={{ duration: mood === 'happy' ? 0.9 : 2.8, repeat: Infinity, ease: 'easeInOut' }}
      style={{ width: size, height: size }}
      className="relative shrink-0 select-none"
    >
      <svg viewBox="0 0 80 80" width={size} height={size} fill="none">
        {/* Soft aura ring */}
        <circle cx="40" cy="42" r="34" fill={cheek} fillOpacity="0.32" />

        {/* Radar ping when scanning */}
        {mood === 'scanning' && (
          <motion.circle
            cx="40"
            cy="42"
            r="30"
            stroke={accent}
            strokeWidth="1.5"
            initial={{ scale: 0.85, opacity: 0.7 }}
            animate={{ scale: 1.25, opacity: 0 }}
            transition={{ duration: 1.4, repeat: Infinity }}
          />
        )}

        {/* Antenna */}
        <line x1="40" y1="16" x2="40" y2="8" stroke="#334155" strokeWidth="2.4" strokeLinecap="round" />
        <motion.circle
          cx="40"
          cy="7"
          r="3.8"
          fill={accent}
          animate={{ scale: mood === 'coding' || mood === 'scanning' ? [1, 1.35, 1] : 1 }}
          transition={{ duration: 0.8, repeat: Infinity }}
        />

        {/* Rounded ceramic body */}
        <rect x="14" y="17" width="52" height="48" rx="20" fill="#FFFFFF" stroke="#0F172A" strokeWidth="2.2" />

        {/* Side ear pods */}
        <rect x="8.5" y="34" width="5.5" height="14" rx="2.75" fill="#E2E8F0" stroke="#0F172A" strokeWidth="1.8" />
        <rect x="66" y="34" width="5.5" height="14" rx="2.75" fill="#E2E8F0" stroke="#0F172A" strokeWidth="1.8" />

        {/* Visor screen */}
        <rect x="21" y="26" width="38" height="24" rx="10" fill="#0F172A" />

        {/* Expressive Eyes */}
        {mood === 'happy' ? (
          <>
            <path d="M 29 39 Q 33 33 37 39" stroke="#34D399" strokeWidth="2.6" strokeLinecap="round" fill="none" />
            <path d="M 43 39 Q 47 33 51 39" stroke="#34D399" strokeWidth="2.6" strokeLinecap="round" fill="none" />
          </>
        ) : mood === 'alert' ? (
          <>
            <path d="M 29 34 L 36 39 L 29 42" stroke="#FB7185" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round" />
            <path d="M 51 34 L 44 39 L 51 42" stroke="#FB7185" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round" />
          </>
        ) : mood === 'coding' ? (
          <>
            <motion.rect
              x="28"
              y="35"
              width="8"
              height="3.5"
              rx="1.75"
              fill="#818CF8"
              animate={{ opacity: [1, 0.35, 1] }}
              transition={{ duration: 0.7, repeat: Infinity }}
            />
            <motion.rect
              x="44"
              y="35"
              width="8"
              height="3.5"
              rx="1.75"
              fill="#38BDF8"
              animate={{ opacity: [0.35, 1, 0.35] }}
              transition={{ duration: 0.7, repeat: Infinity }}
            />
          </>
        ) : (
          <>
            <motion.ellipse
              cx="33"
              cy="37.5"
              rx="3.2"
              ry="3.8"
              fill="#38BDF8"
              animate={{ scaleY: [1, 1, 0.15, 1, 1] }}
              transition={{ duration: 3.6, repeat: Infinity, times: [0, 0.45, 0.5, 0.55, 1] }}
            />
            <motion.ellipse
              cx="47"
              cy="37.5"
              rx="3.2"
              ry="3.8"
              fill="#38BDF8"
              animate={{ scaleY: [1, 1, 0.15, 1, 1] }}
              transition={{ duration: 3.6, repeat: Infinity, times: [0, 0.45, 0.5, 0.55, 1] }}
            />
          </>
        )}

        {/* Cute tiny smile / status bar */}
        {mood !== 'alert' && (
          <path d="M 36 44 Q 40 47.5 44 44" stroke={mood === 'happy' ? '#34D399' : '#7DD3FC'} strokeWidth="2" strokeLinecap="round" fill="none" />
        )}

        {/* Soft pastel cheeks */}
        <circle cx="23" cy="55" r="3" fill={cheek} />
        <circle cx="57" cy="55" r="3" fill={cheek} />

        {/* Mini heart/badge on chest */}
        <rect x="33" y="55" width="14" height="4.5" rx="2.25" fill={accent} fillOpacity="0.85" />

        {/* Shield overlay when intercepting an attack */}
        {mood === 'alert' && (
          <path
            d="M 62 46 L 73 50 V 59 C 73 65 67.5 69 62 71 C 56.5 69 51 65 51 59 V 50 Z"
            fill="#FFE4E6"
            stroke="#E11D48"
            strokeWidth="2"
          />
        )}
      </svg>
    </motion.div>
  );
};
