"""Built-in IP-clean 100-card cEDH tournament pillar presets for 4-seat pod simulations."""

from __future__ import annotations

from pydantic import BaseModel, Field

from commander_sim.combo_models import ComboLine


class CedhPresetDeck(BaseModel):
    """Canonical 100-card singleton cEDH pillar deck using 100% in-universe Scryfall cards."""

    id: str
    name: str
    short_label: str
    archetype: str
    commanders: list[str]
    mainboard: list[str]
    combos: list[ComboLine] = Field(default_factory=list)
    decklist_text: str


_RAW_PRESETS = {
  "rog_si": {
    "id": "rog_si",
    "name": "Rograkh + Silas Renn (Rog-Si)",
    "short_label": "Rog-Si",
    "archetype": "Grixis Turbo Ad Nauseam / Breach / Thoracle",
    "commanders": [
      "Rograkh, Son of Rohgahh",
      "Silas Renn, Seeker Adept"
    ],
    "mainboard": [
      "Ad Nauseam",
      "An Offer You Can't Refuse",
      "Ancient Tomb",
      "Arcane Signet",
      "Arid Mesa",
      "Badlands",
      "Beseech the Mirror",
      "Birgi, God of Storytelling // Harnfel, Horn of Bounty",
      "Blood Crypt",
      "Bloodstained Mire",
      "Brainstorm",
      "Brain Freeze",
      "Cabal Ritual",
      "Chain of Vapor",
      "Chrome Mox",
      "City of Brass",
      "City of Traitors",
      "Command Tower",
      "Culling the Weak",
      "Dark Ritual",
      "Daze",
      "Deadly Rollick",
      "Defense Grid",
      "Deflecting Swat",
      "Demonic Consultation",
      "Demonic Counsel",
      "Demonic Tutor",
      "Diabolic Intent",
      "Fellwar Stone",
      "Fierce Guardianship",
      "Final Fortune",
      "Flare of Duplication",
      "Flooded Strand",
      "Flusterstorm",
      "Force of Negation",
      "Force of Will",
      "Gamble",
      "Gemstone Caverns",
      "Gitaxian Probe",
      "Grim Monolith",
      "Grinding Station",
      "Guild Artisan",
      "Imperial Seal",
      "Infernal Plunge",
      "Jeska's Will",
      "Last Chance",
      "Lion's Eye Diamond",
      "Lotus Petal",
      "Mana Vault",
      "Marsh Flats",
      "Mental Misstep",
      "Mindbreak Trap",
      "Misty Rainforest",
      "Mnemonic Betrayal",
      "Mox Amber",
      "Mox Diamond",
      "Mox Opal",
      "Mystic Remora",
      "Mystical Tutor",
      "Necrodominance",
      "Necropotence",
      "Otawara, Soaring City",
      "Pact of Negation",
      "Paradise Mantle",
      "Phyrexian Tower",
      "Polluted Delta",
      "Praetor's Grasp",
      "Pyroblast",
      "Ragavan, Nimble Pilferer",
      "Rain of Filth",
      "Red Elemental Blast",
      "Rhystic Study",
      "Rite of Flame",
      "Scalding Tarn",
      "Simian Spirit Guide",
      "Snapback",
      "Sol Ring",
      "Springleaf Drum",
      "Steal Enchantment",
      "Steam Vents",
      "Swan Song",
      "Tainted Pact",
      "Talisman of Dominance",
      "Thassa's Oracle",
      "Undercity Sewers",
      "Underground Sea",
      "Underworld Breach",
      "Valley Floodcaller",
      "Vampiric Tutor",
      "Verdant Catacombs",
      "Vexing Bauble",
      "Volcanic Island",
      "Watery Grave",
      "Wheel of Fortune",
      "Windfall",
      "Wishclaw Talisman",
      "Wooded Foothills",
      "Yawgmoth's Will"
    ],
    "combos": [
      {
        "bracket_tag": "P",
        "extra_mana_needed": 0,
        "extra_required_cards": 1,
        "id": "1368-3698--44",
        "is_early_two_card": False,
        "label": "Grinding Station + Underworld Breach",
        "pieces": [
          {
            "card_name": "Grinding Station",
            "must_be_commander": False,
            "zones": [
              "B"
            ]
          },
          {
            "card_name": "Underworld Breach",
            "must_be_commander": False,
            "zones": [
              "B"
            ]
          }
        ],
        "produces": [
          "Infinite self-mill",
          "Near-infinite storm count",
          "Near-infinite mana among colors of legendary creatures and planeswalkers you control"
        ]
      },
      {
        "bracket_tag": "R",
        "extra_mana_needed": 3,
        "extra_required_cards": 0,
        "id": "742-1295",
        "is_early_two_card": True,
        "label": "Demonic Consultation + Thassa's Oracle",
        "pieces": [
          {
            "card_name": "Demonic Consultation",
            "must_be_commander": False,
            "zones": [
              "H"
            ]
          },
          {
            "card_name": "Thassa's Oracle",
            "must_be_commander": False,
            "zones": [
              "H"
            ]
          }
        ],
        "produces": [
          "Exile your library",
          "Win the game"
        ]
      },
      {
        "bracket_tag": "R",
        "extra_mana_needed": 4,
        "extra_required_cards": 0,
        "id": "1295-3093",
        "is_early_two_card": True,
        "label": "Tainted Pact + Thassa's Oracle",
        "pieces": [
          {
            "card_name": "Tainted Pact",
            "must_be_commander": False,
            "zones": [
              "H"
            ]
          },
          {
            "card_name": "Thassa's Oracle",
            "must_be_commander": False,
            "zones": [
              "H"
            ]
          }
        ],
        "produces": [
          "Win the game"
        ]
      },
      {
        "bracket_tag": "P",
        "extra_mana_needed": 0,
        "extra_required_cards": 0,
        "id": "1368-3518-4856",
        "is_early_two_card": False,
        "label": "Brain Freeze + Lion's Eye Diamond + Underworld Breach",
        "pieces": [
          {
            "card_name": "Brain Freeze",
            "must_be_commander": False,
            "zones": [
              "G"
            ]
          },
          {
            "card_name": "Lion's Eye Diamond",
            "must_be_commander": False,
            "zones": [
              "B"
            ]
          },
          {
            "card_name": "Underworld Breach",
            "must_be_commander": False,
            "zones": [
              "B"
            ]
          }
        ],
        "produces": [
          "Infinite self-mill",
          "Near-infinite colored mana",
          "Near-infinite magecraft triggers",
          "Near-infinite mill",
          "Near-infinite storm count"
        ]
      },
      {
        "bracket_tag": "P",
        "extra_mana_needed": 0,
        "extra_required_cards": 0,
        "id": "1368-1414-4856",
        "is_early_two_card": False,
        "label": "Brain Freeze + Lotus Petal + Underworld Breach",
        "pieces": [
          {
            "card_name": "Brain Freeze",
            "must_be_commander": False,
            "zones": [
              "G",
              "H"
            ]
          },
          {
            "card_name": "Lotus Petal",
            "must_be_commander": False,
            "zones": [
              "B"
            ]
          },
          {
            "card_name": "Underworld Breach",
            "must_be_commander": False,
            "zones": [
              "B"
            ]
          }
        ],
        "produces": [
          "Infinite self-mill",
          "Near-infinite magecraft triggers",
          "Near-infinite mill"
        ]
      },
      {
        "bracket_tag": "P",
        "extra_mana_needed": 0,
        "extra_required_cards": 0,
        "id": "1368-2706-3518",
        "is_early_two_card": False,
        "label": "Lion's Eye Diamond + Underworld Breach + Wheel of Fortune",
        "pieces": [
          {
            "card_name": "Lion's Eye Diamond",
            "must_be_commander": False,
            "zones": [
              "B"
            ]
          },
          {
            "card_name": "Underworld Breach",
            "must_be_commander": False,
            "zones": [
              "B"
            ]
          },
          {
            "card_name": "Wheel of Fortune",
            "must_be_commander": False,
            "zones": [
              "G"
            ]
          }
        ],
        "produces": [
          "Infinite draw triggers",
          "Infinite looting",
          "Infinite looting for opponents",
          "Near-infinite storm count"
        ]
      },
      {
        "bracket_tag": "P",
        "extra_mana_needed": 3,
        "extra_required_cards": 0,
        "id": "1368-1878-2706",
        "is_early_two_card": False,
        "label": "Jeska's Will + Underworld Breach + Wheel of Fortune",
        "pieces": [
          {
            "card_name": "Jeska's Will",
            "must_be_commander": False,
            "zones": [
              "G"
            ]
          },
          {
            "card_name": "Underworld Breach",
            "must_be_commander": False,
            "zones": [
              "B"
            ]
          },
          {
            "card_name": "Wheel of Fortune",
            "must_be_commander": False,
            "zones": [
              "G"
            ]
          }
        ],
        "produces": [
          "Infinite draw triggers for all players",
          "Infinite looting for all players",
          "Near-infinite magecraft triggers",
          "Near-infinite storm count"
        ]
      }
    ],
    "decklist_text": "# Commander\n1x Rograkh, Son of Rohgahh\n1x Silas Renn, Seeker Adept\n\n# Mainboard\n1x Ad Nauseam\n1x An Offer You Can't Refuse\n1x Ancient Tomb\n1x Arcane Signet\n1x Arid Mesa\n1x Badlands\n1x Beseech the Mirror\n1x Birgi, God of Storytelling // Harnfel, Horn of Bounty\n1x Blood Crypt\n1x Bloodstained Mire\n1x Brainstorm\n1x Brain Freeze\n1x Cabal Ritual\n1x Chain of Vapor\n1x Chrome Mox\n1x City of Brass\n1x City of Traitors\n1x Command Tower\n1x Culling the Weak\n1x Dark Ritual\n1x Daze\n1x Deadly Rollick\n1x Defense Grid\n1x Deflecting Swat\n1x Demonic Consultation\n1x Demonic Counsel\n1x Demonic Tutor\n1x Diabolic Intent\n1x Fellwar Stone\n1x Fierce Guardianship\n1x Final Fortune\n1x Flare of Duplication\n1x Flooded Strand\n1x Flusterstorm\n1x Force of Negation\n1x Force of Will\n1x Gamble\n1x Gemstone Caverns\n1x Gitaxian Probe\n1x Grim Monolith\n1x Grinding Station\n1x Guild Artisan\n1x Imperial Seal\n1x Infernal Plunge\n1x Jeska's Will\n1x Last Chance\n1x Lion's Eye Diamond\n1x Lotus Petal\n1x Mana Vault\n1x Marsh Flats\n1x Mental Misstep\n1x Mindbreak Trap\n1x Misty Rainforest\n1x Mnemonic Betrayal\n1x Mox Amber\n1x Mox Diamond\n1x Mox Opal\n1x Mystic Remora\n1x Mystical Tutor\n1x Necrodominance\n1x Necropotence\n1x Otawara, Soaring City\n1x Pact of Negation\n1x Paradise Mantle\n1x Phyrexian Tower\n1x Polluted Delta\n1x Praetor's Grasp\n1x Pyroblast\n1x Ragavan, Nimble Pilferer\n1x Rain of Filth\n1x Red Elemental Blast\n1x Rhystic Study\n1x Rite of Flame\n1x Scalding Tarn\n1x Simian Spirit Guide\n1x Snapback\n1x Sol Ring\n1x Springleaf Drum\n1x Steal Enchantment\n1x Steam Vents\n1x Swan Song\n1x Tainted Pact\n1x Talisman of Dominance\n1x Thassa's Oracle\n1x Undercity Sewers\n1x Underground Sea\n1x Underworld Breach\n1x Valley Floodcaller\n1x Vampiric Tutor\n1x Verdant Catacombs\n1x Vexing Bauble\n1x Volcanic Island\n1x Watery Grave\n1x Wheel of Fortune\n1x Windfall\n1x Wishclaw Talisman\n1x Wooded Foothills\n1x Yawgmoth's Will"
  },
  "blue_farm": {
    "id": "blue_farm",
    "name": "Tymna + Kraum (Blue Farm)",
    "short_label": "Blue Farm",
    "archetype": "4c Breach / Intuition / Tithe Midrange",
    "commanders": [
      "Kraum, Ludevic's Opus",
      "Tymna the Weaver"
    ],
    "mainboard": [
      "Ad Nauseam",
      "An Offer You Can't Refuse",
      "Ancient Tomb",
      "Arcane Signet",
      "Arid Mesa",
      "Badlands",
      "Brainstorm",
      "Brain Freeze",
      "Chain of Vapor",
      "Chrome Mox",
      "City of Brass",
      "City of Traitors",
      "Command Tower",
      "Commandeer",
      "Copy Enchantment",
      "Dark Ritual",
      "Deflecting Swat",
      "Demonic Tutor",
      "Diabolic Intent",
      "Dispel",
      "Dragon's Rage Channeler",
      "Emergence Zone",
      "Enlightened Tutor",
      "Esper Sentinel",
      "Exotic Orchard",
      "Faerie Mastermind",
      "Fierce Guardianship",
      "Final Fortune",
      "Firestorm",
      "Flamescroll Celebrant // Revel in Silence",
      "Flare of Duplication",
      "Phantasmal Image",
      "Flooded Strand",
      "Flusterstorm",
      "Force of Negation",
      "Force of Will",
      "Gamble",
      "Gemstone Caverns",
      "Gifts Ungiven",
      "Grand Abolisher",
      "Imperial Seal",
      "Imposter Mech",
      "Into the Flood Maw",
      "Intuition",
      "Lion's Eye Diamond",
      "Drannith Magistrate",
      "Lotus Petal",
      "Mana Confluence",
      "Mana Vault",
      "Marsh Flats",
      "Mayhem Devil",
      "Mental Misstep",
      "Mindbreak Trap",
      "Mirrormade",
      "Misty Rainforest",
      "Mnemonic Betrayal",
      "Mockingbird",
      "Mox Diamond",
      "Mox Opal",
      "Mystic Remora",
      "Mystical Tutor",
      "Orim's Chant",
      "Otawara, Soaring City",
      "Pact of Negation",
      "Dovin's Veto",
      "Plateau",
      "Polluted Delta",
      "Professional Face-Breaker",
      "Ragavan, Nimble Pilferer",
      "Rain of Filth",
      "Ranger-Captain of Eos",
      "Red Elemental Blast",
      "Pyroblast",
      "Rhystic Study",
      "Rite of Flame",
      "Scalding Tarn",
      "Scheming Symmetry",
      "Scrubland",
      "Sevinne's Reclamation",
      "Silence",
      "Simian Spirit Guide",
      "Sink into Stupor // Soporific Springs",
      "Smothering Tithe",
      "Sol Ring",
      "Verdant Catacombs",
      "Storm-Kiln Artist",
      "Swan Song",
      "Tainted Pact",
      "Tarnished Citadel",
      "Archivist of Oghma",
      "Trickbind",
      "Tundra",
      "Underground Sea",
      "Underworld Breach",
      "Valley Floodcaller",
      "Vampiric Tutor",
      "Volcanic Island",
      "Watery Grave"
    ],
    "combos": [
      {
        "bracket_tag": "P",
        "extra_mana_needed": 0,
        "extra_required_cards": 0,
        "id": "1368-3518-4856",
        "is_early_two_card": False,
        "label": "Brain Freeze + Lion's Eye Diamond + Underworld Breach",
        "pieces": [
          {
            "card_name": "Brain Freeze",
            "must_be_commander": False,
            "zones": [
              "G"
            ]
          },
          {
            "card_name": "Lion's Eye Diamond",
            "must_be_commander": False,
            "zones": [
              "B"
            ]
          },
          {
            "card_name": "Underworld Breach",
            "must_be_commander": False,
            "zones": [
              "B"
            ]
          }
        ],
        "produces": [
          "Infinite self-mill",
          "Near-infinite colored mana",
          "Near-infinite magecraft triggers",
          "Near-infinite mill",
          "Near-infinite storm count"
        ]
      },
      {
        "bracket_tag": "P",
        "extra_mana_needed": 0,
        "extra_required_cards": 0,
        "id": "1368-1414-4856",
        "is_early_two_card": False,
        "label": "Brain Freeze + Lotus Petal + Underworld Breach",
        "pieces": [
          {
            "card_name": "Brain Freeze",
            "must_be_commander": False,
            "zones": [
              "G",
              "H"
            ]
          },
          {
            "card_name": "Lotus Petal",
            "must_be_commander": False,
            "zones": [
              "B"
            ]
          },
          {
            "card_name": "Underworld Breach",
            "must_be_commander": False,
            "zones": [
              "B"
            ]
          }
        ],
        "produces": [
          "Infinite self-mill",
          "Near-infinite magecraft triggers",
          "Near-infinite mill"
        ]
      },
      {
        "bracket_tag": "P",
        "extra_mana_needed": 4,
        "extra_required_cards": 0,
        "id": "184-736-4682",
        "is_early_two_card": False,
        "label": "Copy Enchantment + Faerie Mastermind + Smothering Tithe",
        "pieces": [
          {
            "card_name": "Copy Enchantment",
            "must_be_commander": False,
            "zones": [
              "B"
            ]
          },
          {
            "card_name": "Faerie Mastermind",
            "must_be_commander": False,
            "zones": [
              "B"
            ]
          },
          {
            "card_name": "Smothering Tithe",
            "must_be_commander": False,
            "zones": [
              "B"
            ]
          }
        ],
        "produces": [
          "Near-infinite colored mana",
          "Infinite draw triggers for all players",
          "Near-infinite Treasure tokens",
          "Infinite card draw for all players"
        ]
      },
      {
        "bracket_tag": "P",
        "extra_mana_needed": 4,
        "extra_required_cards": 0,
        "id": "184-2210-4682",
        "is_early_two_card": False,
        "label": "Faerie Mastermind + Mirrormade + Smothering Tithe",
        "pieces": [
          {
            "card_name": "Faerie Mastermind",
            "must_be_commander": False,
            "zones": [
              "B"
            ]
          },
          {
            "card_name": "Mirrormade",
            "must_be_commander": False,
            "zones": [
              "H"
            ]
          },
          {
            "card_name": "Smothering Tithe",
            "must_be_commander": False,
            "zones": [
              "B"
            ]
          }
        ],
        "produces": [
          "Near-infinite colored mana",
          "Infinite draw triggers for all players",
          "Near-infinite Treasure tokens",
          "Infinite card draw for all players"
        ]
      }
    ],
    "decklist_text": "# Commander\n1x Kraum, Ludevic's Opus\n1x Tymna the Weaver\n\n# Mainboard\n1x Ad Nauseam\n1x An Offer You Can't Refuse\n1x Ancient Tomb\n1x Arcane Signet\n1x Arid Mesa\n1x Badlands\n1x Brainstorm\n1x Brain Freeze\n1x Chain of Vapor\n1x Chrome Mox\n1x City of Brass\n1x City of Traitors\n1x Command Tower\n1x Commandeer\n1x Copy Enchantment\n1x Dark Ritual\n1x Deflecting Swat\n1x Demonic Tutor\n1x Diabolic Intent\n1x Dispel\n1x Dragon's Rage Channeler\n1x Emergence Zone\n1x Enlightened Tutor\n1x Esper Sentinel\n1x Exotic Orchard\n1x Faerie Mastermind\n1x Fierce Guardianship\n1x Final Fortune\n1x Firestorm\n1x Flamescroll Celebrant // Revel in Silence\n1x Flare of Duplication\n1x Phantasmal Image\n1x Flooded Strand\n1x Flusterstorm\n1x Force of Negation\n1x Force of Will\n1x Gamble\n1x Gemstone Caverns\n1x Gifts Ungiven\n1x Grand Abolisher\n1x Imperial Seal\n1x Imposter Mech\n1x Into the Flood Maw\n1x Intuition\n1x Lion's Eye Diamond\n1x Drannith Magistrate\n1x Lotus Petal\n1x Mana Confluence\n1x Mana Vault\n1x Marsh Flats\n1x Mayhem Devil\n1x Mental Misstep\n1x Mindbreak Trap\n1x Mirrormade\n1x Misty Rainforest\n1x Mnemonic Betrayal\n1x Mockingbird\n1x Mox Diamond\n1x Mox Opal\n1x Mystic Remora\n1x Mystical Tutor\n1x Orim's Chant\n1x Otawara, Soaring City\n1x Pact of Negation\n1x Dovin's Veto\n1x Plateau\n1x Polluted Delta\n1x Professional Face-Breaker\n1x Ragavan, Nimble Pilferer\n1x Rain of Filth\n1x Ranger-Captain of Eos\n1x Red Elemental Blast\n1x Pyroblast\n1x Rhystic Study\n1x Rite of Flame\n1x Scalding Tarn\n1x Scheming Symmetry\n1x Scrubland\n1x Sevinne's Reclamation\n1x Silence\n1x Simian Spirit Guide\n1x Sink into Stupor // Soporific Springs\n1x Smothering Tithe\n1x Sol Ring\n1x Verdant Catacombs\n1x Storm-Kiln Artist\n1x Swan Song\n1x Tainted Pact\n1x Tarnished Citadel\n1x Archivist of Oghma\n1x Trickbind\n1x Tundra\n1x Underground Sea\n1x Underworld Breach\n1x Valley Floodcaller\n1x Vampiric Tutor\n1x Volcanic Island\n1x Watery Grave"
  },
  "kinnan": {
    "id": "kinnan",
    "name": "Kinnan, Bonder Prodigy",
    "short_label": "Kinnan",
    "archetype": "Simic Basalt / Hullbreaker Big-Mana",
    "commanders": [
      "Kinnan, Bonder Prodigy"
    ],
    "mainboard": [
      "An Offer You Can't Refuse",
      "Ancient Tomb",
      "Arcane Signet",
      "Basalt Monolith",
      "Birds of Paradise",
      "Brainstorm",
      "Boseiju, Who Endures",
      "Botanical Sanctum",
      "Breeding Pool",
      "Chain of Vapor",
      "Chord of Calling",
      "Chrome Mox",
      "City of Brass",
      "Clever Impersonator",
      "Colossal Skyturtle",
      "Command Tower",
      "Commandeer",
      "Consecrated Sphinx",
      "Copy Artifact",
      "Copy Enchantment",
      "Arbor Elf",
      "Dispel",
      "Disrupting Shoal",
      "Dizzy Spell",
      "Dramatic Reversal",
      "Drift of Phantasms",
      "Elvish Mystic",
      "Elvish Spirit Guide",
      "Emrakul, the Promised End",
      "Endurance",
      "Enduring Vitality",
      "Exotic Orchard",
      "Faerie Mastermind",
      "Fellwar Stone",
      "Fierce Guardianship",
      "Finale of Devastation",
      "Phantasmal Image",
      "Flesh Duplicate",
      "Flooded Strand",
      "Flusterstorm",
      "Force of Negation",
      "Force of Will",
      "Forest",
      "Fyndhorn Elves",
      "Gemstone Caverns",
      "Gene Pollinator",
      "Grim Monolith",
      "Hidden Strings",
      "High Fae Trickster",
      "Hullbreaker Horror",
      "Imposter Mech",
      "Invasion of Ikoria // Zilortha, Apex of Ikoria",
      "Island",
      "Llanowar Elves",
      "Lotus Petal",
      "Mana Confluence",
      "Mana Vault",
      "Mental Misstep",
      "Mindbreak Trap",
      "Mirage Mirror",
      "Mirrormade",
      "Misdirection",
      "Misty Rainforest",
      "Mockingbird",
      "Mox Amber",
      "Mox Diamond",
      "Mox Opal",
      "Mystic Remora",
      "Nature's Rhythm",
      "Otawara, Soaring City",
      "Pact of Negation",
      "Polluted Delta",
      "Rejuvenating Springs",
      "Rhystic Study",
      "Scalding Tarn",
      "Sink into Stupor // Soporific Springs",
      "Snapback",
      "Sol Ring",
      "Springleaf Drum",
      "Sudden Substitution",
      "Swan Song",
      "Sylvan Library",
      "Talisman of Curiosity",
      "Tarnished Citadel",
      "Bloom Tender",
      "Seedborn Muse",
      "Thrasios, Triton Hero",
      "Transmute Artifact",
      "Trophy Mage",
      "Tropical Island",
      "Twincast",
      "Valley Floodcaller",
      "Verdant Catacombs",
      "Volatile Stormdrake",
      "Pollywog Prodigy",
      "Waterlogged Grove",
      "Windswept Heath",
      "Wooded Foothills",
      "Yavimaya Coast"
    ],
    "combos": [
      {
        "bracket_tag": "R",
        "extra_mana_needed": 0,
        "extra_required_cards": 0,
        "id": "129-4131",
        "is_early_two_card": True,
        "label": "Basalt Monolith + Kinnan, Bonder Prodigy",
        "pieces": [
          {
            "card_name": "Basalt Monolith",
            "must_be_commander": False,
            "zones": [
              "B"
            ]
          },
          {
            "card_name": "Kinnan, Bonder Prodigy",
            "must_be_commander": False,
            "zones": [
              "B"
            ]
          }
        ],
        "produces": [
          "Infinite colorless mana"
        ]
      },
      {
        "bracket_tag": "P",
        "extra_mana_needed": 0,
        "extra_required_cards": 1,
        "id": "513-2364--47",
        "is_early_two_card": False,
        "label": "Hullbreaker Horror + Mana Vault",
        "pieces": [
          {
            "card_name": "Hullbreaker Horror",
            "must_be_commander": False,
            "zones": [
              "B"
            ]
          },
          {
            "card_name": "Mana Vault",
            "must_be_commander": False,
            "zones": [
              "B"
            ]
          }
        ],
        "produces": [
          "Infinite colorless mana",
          "Infinite storm count"
        ]
      },
      {
        "bracket_tag": "S",
        "extra_mana_needed": 0,
        "extra_required_cards": 0,
        "id": "513-3682",
        "is_early_two_card": True,
        "label": "Hullbreaker Horror + Mox Amber",
        "pieces": [
          {
            "card_name": "Hullbreaker Horror",
            "must_be_commander": False,
            "zones": [
              "B"
            ]
          },
          {
            "card_name": "Mox Amber",
            "must_be_commander": False,
            "zones": [
              "B"
            ]
          }
        ],
        "produces": [
          "Infinite creature ETB",
          "Infinite creature LTB",
          "Infinite colored mana",
          "Infinite storm count"
        ]
      },
      {
        "bracket_tag": "E",
        "extra_mana_needed": 0,
        "extra_required_cards": 1,
        "id": "513-5034--46",
        "is_early_two_card": False,
        "label": "Hullbreaker Horror + Sol Ring",
        "pieces": [
          {
            "card_name": "Hullbreaker Horror",
            "must_be_commander": False,
            "zones": [
              "B"
            ]
          },
          {
            "card_name": "Sol Ring",
            "must_be_commander": False,
            "zones": [
              "B"
            ]
          }
        ],
        "produces": [
          "Infinite colorless mana",
          "Infinite storm count"
        ]
      }
    ],
    "decklist_text": "# Commander\n1x Kinnan, Bonder Prodigy\n\n# Mainboard\n1x An Offer You Can't Refuse\n1x Ancient Tomb\n1x Arcane Signet\n1x Basalt Monolith\n1x Birds of Paradise\n1x Brainstorm\n1x Boseiju, Who Endures\n1x Botanical Sanctum\n1x Breeding Pool\n1x Chain of Vapor\n1x Chord of Calling\n1x Chrome Mox\n1x City of Brass\n1x Clever Impersonator\n1x Colossal Skyturtle\n1x Command Tower\n1x Commandeer\n1x Consecrated Sphinx\n1x Copy Artifact\n1x Copy Enchantment\n1x Arbor Elf\n1x Dispel\n1x Disrupting Shoal\n1x Dizzy Spell\n1x Dramatic Reversal\n1x Drift of Phantasms\n1x Elvish Mystic\n1x Elvish Spirit Guide\n1x Emrakul, the Promised End\n1x Endurance\n1x Enduring Vitality\n1x Exotic Orchard\n1x Faerie Mastermind\n1x Fellwar Stone\n1x Fierce Guardianship\n1x Finale of Devastation\n1x Phantasmal Image\n1x Flesh Duplicate\n1x Flooded Strand\n1x Flusterstorm\n1x Force of Negation\n1x Force of Will\n1x Forest\n1x Fyndhorn Elves\n1x Gemstone Caverns\n1x Gene Pollinator\n1x Grim Monolith\n1x Hidden Strings\n1x High Fae Trickster\n1x Hullbreaker Horror\n1x Imposter Mech\n1x Invasion of Ikoria // Zilortha, Apex of Ikoria\n1x Island\n1x Llanowar Elves\n1x Lotus Petal\n1x Mana Confluence\n1x Mana Vault\n1x Mental Misstep\n1x Mindbreak Trap\n1x Mirage Mirror\n1x Mirrormade\n1x Misdirection\n1x Misty Rainforest\n1x Mockingbird\n1x Mox Amber\n1x Mox Diamond\n1x Mox Opal\n1x Mystic Remora\n1x Nature's Rhythm\n1x Otawara, Soaring City\n1x Pact of Negation\n1x Polluted Delta\n1x Rejuvenating Springs\n1x Rhystic Study\n1x Scalding Tarn\n1x Sink into Stupor // Soporific Springs\n1x Snapback\n1x Sol Ring\n1x Springleaf Drum\n1x Sudden Substitution\n1x Swan Song\n1x Sylvan Library\n1x Talisman of Curiosity\n1x Tarnished Citadel\n1x Bloom Tender\n1x Seedborn Muse\n1x Thrasios, Triton Hero\n1x Transmute Artifact\n1x Trophy Mage\n1x Tropical Island\n1x Twincast\n1x Valley Floodcaller\n1x Verdant Catacombs\n1x Volatile Stormdrake\n1x Pollywog Prodigy\n1x Waterlogged Grove\n1x Windswept Heath\n1x Wooded Foothills\n1x Yavimaya Coast"
  },
  "tymna_thrasios": {
    "id": "tymna_thrasios",
    "name": "Tymna + Thrasios (TnT)",
    "short_label": "TnT",
    "archetype": "4c Cradle / Devoted Druid Midrange",
    "commanders": [
      "Thrasios, Triton Hero",
      "Tymna the Weaver"
    ],
    "mainboard": [
      "An Offer You Can't Refuse",
      "Ancient Tomb",
      "Archivist of Oghma",
      "Bayou",
      "Beseech the Mirror",
      "Biomancer's Familiar",
      "Birds of Paradise",
      "Brainstorm",
      "Boseiju, Who Endures",
      "Chord of Calling",
      "Chrome Mox",
      "City of Brass",
      "City of Traitors",
      "Clever Impersonator",
      "Command Tower",
      "Commandeer",
      "Copy Enchantment",
      "Crop Rotation",
      "Dark Ritual",
      "Deadly Rollick",
      "Deathrite Shaman",
      "Demonic Tutor",
      "Devoted Druid",
      "Dispel",
      "Eldritch Evolution",
      "Elvish Spirit Guide",
      "Emergence Zone",
      "Endurance",
      "Enlightened Tutor",
      "Esper Sentinel",
      "Exotic Orchard",
      "Faerie Mastermind",
      "Fierce Guardianship",
      "Finale of Devastation",
      "Phantasmal Image",
      "Flooded Strand",
      "Flusterstorm",
      "Force of Negation",
      "Force of Will",
      "Gaea's Cradle",
      "Gemstone Caverns",
      "Gilded Drake",
      "Green Sun's Zenith",
      "Hazel's Brewmaster",
      "High Fae Trickster",
      "Imperial Seal",
      "Kinnan, Bonder Prodigy",
      "Drannith Magistrate",
      "Lotus Petal",
      "Mana Confluence",
      "Mana Vault",
      "Marsh Flats",
      "Mental Misstep",
      "Mindbreak Trap",
      "Mirrormade",
      "Misdirection",
      "Misty Rainforest",
      "Mockingbird",
      "Mox Amber",
      "Mox Diamond",
      "Mystic Remora",
      "Nature's Rhythm",
      "Neoform",
      "Noble Hierarch",
      "Opposition Agent",
      "Orim's Chant",
      "Otawara, Soaring City",
      "Pact of Negation",
      "Dovin's Veto",
      "Polluted Delta",
      "Ranger-Captain of Eos",
      "Rhystic Study",
      "Savannah",
      "Scalding Tarn",
      "Scrubland",
      "Silence",
      "Sink into Stupor // Soporific Springs",
      "Smothering Tithe",
      "Sol Ring",
      "Forbidden Orchard",
      "Survival of the Fittest",
      "Swan Song",
      "Tarnished Citadel",
      "Pollywog Prodigy",
      "Teferi, Mage of Zhalfir",
      "Bloom Tender",
      "Timetwister",
      "Training Grounds",
      "Tropical Island",
      "Tundra",
      "Underground Sea",
      "Vampiric Tutor",
      "Veil of Summer",
      "Verdant Catacombs",
      "Volatile Stormdrake",
      "Ledger Shredder",
      "Windswept Heath",
      "Wooded Foothills"
    ],
    "combos": [
      {
        "bracket_tag": "S",
        "extra_mana_needed": 0,
        "extra_required_cards": 0,
        "id": "4762-5856",
        "is_early_two_card": True,
        "label": "Devoted Druid + Hazel's Brewmaster",
        "pieces": [
          {
            "card_name": "Devoted Druid",
            "must_be_commander": False,
            "zones": [
              "E"
            ]
          },
          {
            "card_name": "Hazel's Brewmaster",
            "must_be_commander": False,
            "zones": [
              "B"
            ]
          }
        ],
        "produces": [
          "Infinite green mana"
        ]
      },
      {
        "bracket_tag": "P",
        "extra_mana_needed": 2,
        "extra_required_cards": 0,
        "id": "184-1912-4682",
        "is_early_two_card": False,
        "label": "Biomancer's Familiar + Faerie Mastermind + Smothering Tithe",
        "pieces": [
          {
            "card_name": "Biomancer's Familiar",
            "must_be_commander": False,
            "zones": [
              "B"
            ]
          },
          {
            "card_name": "Faerie Mastermind",
            "must_be_commander": False,
            "zones": [
              "B"
            ]
          },
          {
            "card_name": "Smothering Tithe",
            "must_be_commander": False,
            "zones": [
              "B"
            ]
          }
        ],
        "produces": [
          "Infinite card draw for all players",
          "Infinite draw triggers for all players",
          "Near-infinite colored mana",
          "Near-infinite colorless mana",
          "Near-infinite Treasure tokens"
        ]
      },
      {
        "bracket_tag": "P",
        "extra_mana_needed": 2,
        "extra_required_cards": 0,
        "id": "184-4682-4893",
        "is_early_two_card": False,
        "label": "Faerie Mastermind + Smothering Tithe + Training Grounds",
        "pieces": [
          {
            "card_name": "Faerie Mastermind",
            "must_be_commander": False,
            "zones": [
              "B"
            ]
          },
          {
            "card_name": "Smothering Tithe",
            "must_be_commander": False,
            "zones": [
              "B"
            ]
          },
          {
            "card_name": "Training Grounds",
            "must_be_commander": False,
            "zones": [
              "B"
            ]
          }
        ],
        "produces": [
          "Infinite card draw for all players",
          "Infinite draw triggers for all players",
          "Near-infinite colored mana",
          "Near-infinite colorless mana",
          "Near-infinite Treasure tokens"
        ]
      },
      {
        "bracket_tag": "P",
        "extra_mana_needed": 4,
        "extra_required_cards": 0,
        "id": "184-4682-4753",
        "is_early_two_card": False,
        "label": "Clever Impersonator + Faerie Mastermind + Smothering Tithe",
        "pieces": [
          {
            "card_name": "Clever Impersonator",
            "must_be_commander": False,
            "zones": [
              "H"
            ]
          },
          {
            "card_name": "Faerie Mastermind",
            "must_be_commander": False,
            "zones": [
              "B"
            ]
          },
          {
            "card_name": "Smothering Tithe",
            "must_be_commander": False,
            "zones": [
              "B"
            ]
          }
        ],
        "produces": [
          "Near-infinite colored mana",
          "Infinite draw triggers for all players",
          "Near-infinite Treasure tokens",
          "Infinite card draw for all players"
        ]
      },
      {
        "bracket_tag": "P",
        "extra_mana_needed": 4,
        "extra_required_cards": 0,
        "id": "184-736-4682",
        "is_early_two_card": False,
        "label": "Copy Enchantment + Faerie Mastermind + Smothering Tithe",
        "pieces": [
          {
            "card_name": "Copy Enchantment",
            "must_be_commander": False,
            "zones": [
              "B"
            ]
          },
          {
            "card_name": "Faerie Mastermind",
            "must_be_commander": False,
            "zones": [
              "B"
            ]
          },
          {
            "card_name": "Smothering Tithe",
            "must_be_commander": False,
            "zones": [
              "B"
            ]
          }
        ],
        "produces": [
          "Near-infinite colored mana",
          "Infinite draw triggers for all players",
          "Near-infinite Treasure tokens",
          "Infinite card draw for all players"
        ]
      },
      {
        "bracket_tag": "P",
        "extra_mana_needed": 4,
        "extra_required_cards": 0,
        "id": "129-184-4682",
        "is_early_two_card": False,
        "label": "Faerie Mastermind + Kinnan, Bonder Prodigy + Smothering Tithe",
        "pieces": [
          {
            "card_name": "Faerie Mastermind",
            "must_be_commander": False,
            "zones": [
              "B"
            ]
          },
          {
            "card_name": "Kinnan, Bonder Prodigy",
            "must_be_commander": False,
            "zones": [
              "B"
            ]
          },
          {
            "card_name": "Smothering Tithe",
            "must_be_commander": False,
            "zones": [
              "B"
            ]
          }
        ],
        "produces": [
          "Infinite card draw for all players",
          "Infinite draw triggers for all players",
          "Near-infinite Treasure tokens",
          "Near-infinite colored mana",
          "Near-infinite colorless mana"
        ]
      },
      {
        "bracket_tag": "P",
        "extra_mana_needed": 4,
        "extra_required_cards": 0,
        "id": "184-2210-4682",
        "is_early_two_card": False,
        "label": "Faerie Mastermind + Mirrormade + Smothering Tithe",
        "pieces": [
          {
            "card_name": "Faerie Mastermind",
            "must_be_commander": False,
            "zones": [
              "B"
            ]
          },
          {
            "card_name": "Mirrormade",
            "must_be_commander": False,
            "zones": [
              "H"
            ]
          },
          {
            "card_name": "Smothering Tithe",
            "must_be_commander": False,
            "zones": [
              "B"
            ]
          }
        ],
        "produces": [
          "Near-infinite colored mana",
          "Infinite draw triggers for all players",
          "Near-infinite Treasure tokens",
          "Infinite card draw for all players"
        ]
      }
    ],
    "decklist_text": "# Commander\n1x Thrasios, Triton Hero\n1x Tymna the Weaver\n\n# Mainboard\n1x An Offer You Can't Refuse\n1x Ancient Tomb\n1x Archivist of Oghma\n1x Bayou\n1x Beseech the Mirror\n1x Biomancer's Familiar\n1x Birds of Paradise\n1x Brainstorm\n1x Boseiju, Who Endures\n1x Chord of Calling\n1x Chrome Mox\n1x City of Brass\n1x City of Traitors\n1x Clever Impersonator\n1x Command Tower\n1x Commandeer\n1x Copy Enchantment\n1x Crop Rotation\n1x Dark Ritual\n1x Deadly Rollick\n1x Deathrite Shaman\n1x Demonic Tutor\n1x Devoted Druid\n1x Dispel\n1x Eldritch Evolution\n1x Elvish Spirit Guide\n1x Emergence Zone\n1x Endurance\n1x Enlightened Tutor\n1x Esper Sentinel\n1x Exotic Orchard\n1x Faerie Mastermind\n1x Fierce Guardianship\n1x Finale of Devastation\n1x Phantasmal Image\n1x Flooded Strand\n1x Flusterstorm\n1x Force of Negation\n1x Force of Will\n1x Gaea's Cradle\n1x Gemstone Caverns\n1x Gilded Drake\n1x Green Sun's Zenith\n1x Hazel's Brewmaster\n1x High Fae Trickster\n1x Imperial Seal\n1x Kinnan, Bonder Prodigy\n1x Drannith Magistrate\n1x Lotus Petal\n1x Mana Confluence\n1x Mana Vault\n1x Marsh Flats\n1x Mental Misstep\n1x Mindbreak Trap\n1x Mirrormade\n1x Misdirection\n1x Misty Rainforest\n1x Mockingbird\n1x Mox Amber\n1x Mox Diamond\n1x Mystic Remora\n1x Nature's Rhythm\n1x Neoform\n1x Noble Hierarch\n1x Opposition Agent\n1x Orim's Chant\n1x Otawara, Soaring City\n1x Pact of Negation\n1x Dovin's Veto\n1x Polluted Delta\n1x Ranger-Captain of Eos\n1x Rhystic Study\n1x Savannah\n1x Scalding Tarn\n1x Scrubland\n1x Silence\n1x Sink into Stupor // Soporific Springs\n1x Smothering Tithe\n1x Sol Ring\n1x Forbidden Orchard\n1x Survival of the Fittest\n1x Swan Song\n1x Tarnished Citadel\n1x Pollywog Prodigy\n1x Teferi, Mage of Zhalfir\n1x Bloom Tender\n1x Timetwister\n1x Training Grounds\n1x Tropical Island\n1x Tundra\n1x Underground Sea\n1x Vampiric Tutor\n1x Veil of Summer\n1x Verdant Catacombs\n1x Volatile Stormdrake\n1x Ledger Shredder\n1x Windswept Heath\n1x Wooded Foothills"
  },
  "tivit": {
    "id": "tivit",
    "name": "Tivit, Seller of Secrets",
    "short_label": "Tivit",
    "archetype": "Esper Time Sieve / Kitten Control",
    "commanders": [
      "Tivit, Seller of Secrets"
    ],
    "mainboard": [
      "Amphibian Downpour",
      "An Offer You Can't Refuse",
      "Ancient Tomb",
      "Arcane Signet",
      "Archivist of Oghma",
      "Blind Obedience",
      "Cavern of Souls",
      "Chrome Mox",
      "City of Brass",
      "Command Tower",
      "Containment Priest",
      "Counterspell",
      "Cyclonic Rift",
      "Dark Ritual",
      "Delay",
      "Demonic Consultation",
      "Demonic Tutor",
      "Displacer Kitten",
      "Disruptor Flute",
      "Drannith Magistrate",
      "Enlightened Tutor",
      "Esper Sentinel",
      "Exotic Orchard",
      "Fellwar Stone",
      "Fierce Guardianship",
      "Final Showdown",
      "Flooded Strand",
      "Flusterstorm",
      "Force of Negation",
      "Force of Will",
      "Gemstone Caverns",
      "Gilded Drake",
      "Godless Shrine",
      "Grafdigger's Cage",
      "Grand Abolisher",
      "Hallowed Fountain",
      "Imperial Seal",
      "Island",
      "Karn, the Great Creator",
      "Dauthi Voidwalker",
      "Lotus Petal",
      "Mana Confluence",
      "Mana Drain",
      "Mana Vault",
      "Marsh Flats",
      "Mental Misstep",
      "Meticulous Archive",
      "Minamo, School at Water's Edge",
      "Mindbreak Trap",
      "Mnemonic Betrayal",
      "Mockingbird",
      "Morphic Pool",
      "Mox Diamond",
      "Mox Opal",
      "Mystic Remora",
      "Opposition Agent",
      "Faerie Mastermind",
      "Otawara, Soaring City",
      "Pact of Negation",
      "Phyrexian Metamorph",
      "Polluted Delta",
      "Ranger-Captain of Eos",
      "Rev, Tithe Extractor",
      "Rhystic Study",
      "Scalding Tarn",
      "Scrubland",
      "Sea of Clouds",
      "Sevinne's Reclamation",
      "Silence",
      "Smothering Tithe",
      "Sol Ring",
      "Solitude",
      "Stormscape Familiar",
      "Swan Song",
      "Swords to Plowshares",
      "Tainted Pact",
      "Talion, the Kindly Lord",
      "Talisman of Dominance",
      "Talisman of Progress",
      "Talon Gates of Madara",
      "Teferi, Time Raveler",
      "Thassa's Oracle",
      "Mystical Tutor",
      "Thraben Charm",
      "Time Sieve",
      "Touch the Spirit Realm",
      "Toxic Deluge",
      "Transmute Artifact",
      "Tundra",
      "Underground Sea",
      "Urborg, Tomb of Yawgmoth",
      "Urza's Saga",
      "Urza, Lord High Artificer",
      "Vampiric Tutor",
      "Vanishing Verse",
      "Vault of Champions",
      "Watery Grave",
      "Whir of Invention",
      "Wishclaw Talisman"
    ],
    "combos": [
      {
        "bracket_tag": "R",
        "extra_mana_needed": 0,
        "extra_required_cards": 0,
        "id": "1558-1977",
        "is_early_two_card": True,
        "label": "Time Sieve + Tivit, Seller of Secrets",
        "pieces": [
          {
            "card_name": "Time Sieve",
            "must_be_commander": False,
            "zones": [
              "B"
            ]
          },
          {
            "card_name": "Tivit, Seller of Secrets",
            "must_be_commander": False,
            "zones": [
              "B"
            ]
          }
        ],
        "produces": [
          "Near-infinite turns",
          "Lock"
        ]
      },
      {
        "bracket_tag": "R",
        "extra_mana_needed": 3,
        "extra_required_cards": 0,
        "id": "742-1295",
        "is_early_two_card": True,
        "label": "Demonic Consultation + Thassa's Oracle",
        "pieces": [
          {
            "card_name": "Demonic Consultation",
            "must_be_commander": False,
            "zones": [
              "H"
            ]
          },
          {
            "card_name": "Thassa's Oracle",
            "must_be_commander": False,
            "zones": [
              "H"
            ]
          }
        ],
        "produces": [
          "Exile your library",
          "Win the game"
        ]
      },
      {
        "bracket_tag": "R",
        "extra_mana_needed": 4,
        "extra_required_cards": 0,
        "id": "1295-3093",
        "is_early_two_card": True,
        "label": "Tainted Pact + Thassa's Oracle",
        "pieces": [
          {
            "card_name": "Tainted Pact",
            "must_be_commander": False,
            "zones": [
              "H"
            ]
          },
          {
            "card_name": "Thassa's Oracle",
            "must_be_commander": False,
            "zones": [
              "H"
            ]
          }
        ],
        "produces": [
          "Win the game"
        ]
      },
      {
        "bracket_tag": "E",
        "extra_mana_needed": 0,
        "extra_required_cards": 0,
        "id": "1170-4009-4761",
        "is_early_two_card": False,
        "label": "Displacer Kitten + Mox Opal + Teferi, Time Raveler",
        "pieces": [
          {
            "card_name": "Displacer Kitten",
            "must_be_commander": False,
            "zones": [
              "B"
            ]
          },
          {
            "card_name": "Mox Opal",
            "must_be_commander": False,
            "zones": [
              "H"
            ]
          },
          {
            "card_name": "Teferi, Time Raveler",
            "must_be_commander": False,
            "zones": [
              "B"
            ]
          }
        ],
        "produces": [
          "Infinite card draw",
          "Infinite draw triggers",
          "Near-infinite colored mana",
          "Near-infinite storm count"
        ]
      },
      {
        "bracket_tag": "P",
        "extra_mana_needed": 1,
        "extra_required_cards": 0,
        "id": "1170-2364-4761",
        "is_early_two_card": False,
        "label": "Displacer Kitten + Mana Vault + Teferi, Time Raveler",
        "pieces": [
          {
            "card_name": "Displacer Kitten",
            "must_be_commander": False,
            "zones": [
              "B"
            ]
          },
          {
            "card_name": "Mana Vault",
            "must_be_commander": False,
            "zones": [
              "H"
            ]
          },
          {
            "card_name": "Teferi, Time Raveler",
            "must_be_commander": False,
            "zones": [
              "B"
            ]
          }
        ],
        "produces": [
          "Infinite card draw",
          "Infinite draw triggers",
          "Near-infinite colorless mana",
          "Near-infinite storm count"
        ]
      },
      {
        "bracket_tag": "E",
        "extra_mana_needed": 1,
        "extra_required_cards": 0,
        "id": "1170-4761-5034",
        "is_early_two_card": False,
        "label": "Displacer Kitten + Sol Ring + Teferi, Time Raveler",
        "pieces": [
          {
            "card_name": "Displacer Kitten",
            "must_be_commander": False,
            "zones": [
              "B"
            ]
          },
          {
            "card_name": "Sol Ring",
            "must_be_commander": False,
            "zones": [
              "H"
            ]
          },
          {
            "card_name": "Teferi, Time Raveler",
            "must_be_commander": False,
            "zones": [
              "B"
            ]
          }
        ],
        "produces": [
          "Infinite card draw",
          "Infinite draw triggers",
          "Near-infinite colorless mana",
          "Near-infinite storm count"
        ]
      }
    ],
    "decklist_text": "# Commander\n1x Tivit, Seller of Secrets\n\n# Mainboard\n1x Amphibian Downpour\n1x An Offer You Can't Refuse\n1x Ancient Tomb\n1x Arcane Signet\n1x Archivist of Oghma\n1x Blind Obedience\n1x Cavern of Souls\n1x Chrome Mox\n1x City of Brass\n1x Command Tower\n1x Containment Priest\n1x Counterspell\n1x Cyclonic Rift\n1x Dark Ritual\n1x Delay\n1x Demonic Consultation\n1x Demonic Tutor\n1x Displacer Kitten\n1x Disruptor Flute\n1x Drannith Magistrate\n1x Enlightened Tutor\n1x Esper Sentinel\n1x Exotic Orchard\n1x Fellwar Stone\n1x Fierce Guardianship\n1x Final Showdown\n1x Flooded Strand\n1x Flusterstorm\n1x Force of Negation\n1x Force of Will\n1x Gemstone Caverns\n1x Gilded Drake\n1x Godless Shrine\n1x Grafdigger's Cage\n1x Grand Abolisher\n1x Hallowed Fountain\n1x Imperial Seal\n1x Island\n1x Karn, the Great Creator\n1x Dauthi Voidwalker\n1x Lotus Petal\n1x Mana Confluence\n1x Mana Drain\n1x Mana Vault\n1x Marsh Flats\n1x Mental Misstep\n1x Meticulous Archive\n1x Minamo, School at Water's Edge\n1x Mindbreak Trap\n1x Mnemonic Betrayal\n1x Mockingbird\n1x Morphic Pool\n1x Mox Diamond\n1x Mox Opal\n1x Mystic Remora\n1x Opposition Agent\n1x Faerie Mastermind\n1x Otawara, Soaring City\n1x Pact of Negation\n1x Phyrexian Metamorph\n1x Polluted Delta\n1x Ranger-Captain of Eos\n1x Rev, Tithe Extractor\n1x Rhystic Study\n1x Scalding Tarn\n1x Scrubland\n1x Sea of Clouds\n1x Sevinne's Reclamation\n1x Silence\n1x Smothering Tithe\n1x Sol Ring\n1x Solitude\n1x Stormscape Familiar\n1x Swan Song\n1x Swords to Plowshares\n1x Tainted Pact\n1x Talion, the Kindly Lord\n1x Talisman of Dominance\n1x Talisman of Progress\n1x Talon Gates of Madara\n1x Teferi, Time Raveler\n1x Thassa's Oracle\n1x Mystical Tutor\n1x Thraben Charm\n1x Time Sieve\n1x Touch the Spirit Realm\n1x Toxic Deluge\n1x Transmute Artifact\n1x Tundra\n1x Underground Sea\n1x Urborg, Tomb of Yawgmoth\n1x Urza's Saga\n1x Urza, Lord High Artificer\n1x Vampiric Tutor\n1x Vanishing Verse\n1x Vault of Champions\n1x Watery Grave\n1x Whir of Invention\n1x Wishclaw Talisman"
  }
}

CEDH_PILLAR_PRESETS: dict[str, CedhPresetDeck] = {
    key: CedhPresetDeck.model_validate(val)
    for key, val in _RAW_PRESETS.items()
}

CEDH_POD_LINEUPS: dict[str, list[str]] = {
  "cedh_midrange_meta": [
    "blue_farm",
    "kinnan",
    "tivit"
  ],
  "cedh_turbo_race": [
    "rog_si",
    "blue_farm",
    "tymna_thrasios"
  ],
  "cedh_creature_grind": [
    "kinnan",
    "tymna_thrasios",
    "tivit"
  ]
}
