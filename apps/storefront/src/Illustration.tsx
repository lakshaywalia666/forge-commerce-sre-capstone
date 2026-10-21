export type Gear = "notebook" | "cable" | "adapter" | "other";
export function gear(sku: string): Gear {
  if (sku.includes("NOTEBOOK")) return "notebook";
  if (sku.includes("CABLE")) return "cable";
  if (sku.includes("ADAPTER")) return "adapter";
  return "other";
}
export function Illustration({ kind }: { kind: Gear }) {
  return (
    <svg
      className={`gear-art ${kind}`}
      viewBox="0 0 300 240"
      fill="none"
      aria-hidden="true"
    >
      <ellipse
        cx="153"
        cy="205"
        rx="79"
        ry="10"
        fill="currentColor"
        opacity=".08"
      />
      {kind === "notebook" ? (
        <g transform="translate(78 29) rotate(-12 76 89)">
          <rect x="5" y="5" width="145" height="179" rx="8" fill="#a55b3f" />
          <rect x="5" y="4" width="142" height="174" rx="7" fill="#e8dfcc" />
          <path d="M15 167h125M15 171h125" stroke="#bdb4a0" />
          <rect width="144" height="172" rx="7" fill="#c8744f" />
          <path d="M14 0v172" stroke="#f4b48b" strokeOpacity=".55" />
          <rect x="112" width="6" height="172" fill="#76432f" />
          <path d="m40 58 15-26 15 26H40Z" stroke="#f6d9ba" strokeWidth="2" />
          <path d="M55 46v10m-4-5h8" stroke="#f6d9ba" />
          <text
            x="36"
            y="88"
            fill="#fae4c9"
            fontSize="18"
            fontFamily="monospace"
            letterSpacing="3"
          >
            FORGE
          </text>
          <text
            x="37"
            y="107"
            fill="#f6d9ba"
            fontSize="8"
            fontFamily="monospace"
            letterSpacing="1"
          >
            FIELD NOTES / 01
          </text>
          <path d="M37 130h45" stroke="#edb18a" />
          <path d="M43 174v15l8-5 8 5v-15" fill="#2f4240" />
        </g>
      ) : kind === "cable" ? (
        <g strokeLinecap="round" strokeLinejoin="round">
          <path
            d="M93 173c-35-2-43-82 24-99 67-18 124 17 107 73-13 41-79 47-106 16-35-41-5-84 43-84 47 0 61 35 44 63-15 25-47 27-62 6-17-23 1-44 23-40 23 5 24 24 6 27-24 5-48 45-83 37"
            stroke="#263a39"
            strokeWidth="13"
          />
          <path
            d="M92 171c-33-2-41-79 24-96 67-18 123 17 106 71"
            stroke="#66807a"
            strokeWidth="3"
          />
          <path
            d="M90 173 67 165m103-30 39-72"
            stroke="#263a39"
            strokeWidth="12"
          />
          <g transform="translate(39 145) rotate(18 15 12)">
            <rect
              width="34"
              height="23"
              rx="3"
              fill="#9daaa0"
              stroke="#536960"
              strokeWidth="2"
            />
            <path
              d="M3 5h10m-10 5h10m-10 5h10"
              stroke="#d8b87b"
              strokeWidth="3"
            />
            <path d="M26 2v19" stroke="#536960" />
          </g>
          <g transform="translate(197 35) rotate(28 12 18)">
            <rect
              width="25"
              height="37"
              rx="3"
              fill="#9daaa0"
              stroke="#536960"
              strokeWidth="2"
            />
            <path
              d="M5 4v11m5-11v11m5-11v11"
              stroke="#d8b87b"
              strokeWidth="3"
            />
            <path d="M2 28h21" stroke="#536960" />
          </g>
        </g>
      ) : kind === "adapter" ? (
        <g transform="rotate(-13 150 130)">
          <path
            d="M149 103V67c0-26 40-26 40-49"
            stroke="#3e4549"
            strokeWidth="9"
          />
          <rect x="180" y="2" width="18" height="28" rx="5" fill="#8d969b" />
          <rect x="183" width="12" height="12" rx="2" fill="#c1c5c5" />
          <rect x="78" y="108" width="147" height="78" rx="12" fill="#404a4f" />
          <rect x="78" y="101" width="147" height="75" rx="12" fill="#899397" />
          <path d="M89 105h123" stroke="#bdc4c4" strokeWidth="2" />
          <rect x="91" y="123" width="38" height="12" rx="2" fill="#34424c" />
          <rect x="95" y="127" width="30" height="4" fill="#5d8ba0" />
          <rect x="139" y="123" width="38" height="12" rx="2" fill="#34424c" />
          <rect x="143" y="127" width="30" height="4" fill="#5d8ba0" />
          <rect x="187" y="122" width="22" height="14" rx="5" fill="#34424c" />
          <text
            x="130"
            y="159"
            fill="#e8ebea"
            fontSize="9"
            fontFamily="monospace"
            letterSpacing="3"
          >
            FORGE
          </text>
        </g>
      ) : (
        <g stroke="currentColor" strokeWidth="3">
          <path d="m150 48 65 38v77l-65 38-65-38V86l65-38Z" />
          <path d="m85 86 65 38 65-38m-65 38v77m-33-134 65 38" />
        </g>
      )}
    </svg>
  );
}
