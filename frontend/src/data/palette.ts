export interface PaletteItem {
  componentType: string;
  category: 'General' | 'Data' | 'Messaging' | 'Network' | 'Compute' | 'AI';
  label: string;
  glyph: string;
  defaultWidth: number;
  defaultHeight: number;
  kind?: 'component' | 'sticky' | 'text' | 'shape';
}

export const PALETTE_ITEMS: PaletteItem[] = [
  { componentType: 'service', category: 'General', label: 'Service / Process', glyph: '▭', defaultWidth: 150, defaultHeight: 72 },
  { componentType: 'rounded_rect', category: 'General', label: 'Rounded Box', glyph: '▢', defaultWidth: 150, defaultHeight: 72, kind: 'shape' },
  { componentType: 'text', category: 'General', label: 'Text Label', glyph: 'T', defaultWidth: 140, defaultHeight: 40, kind: 'text' },
  { componentType: 'sticky_note', category: 'General', label: 'Sticky Note', glyph: '🗒', defaultWidth: 180, defaultHeight: 120, kind: 'sticky' },
  { componentType: 'boundary', category: 'General', label: 'Boundary / Group', glyph: '⬚', defaultWidth: 260, defaultHeight: 180, kind: 'shape' },
  { componentType: 'generic_icon', category: 'General', label: 'Generic Node', glyph: '◈', defaultWidth: 130, defaultHeight: 70 },

  { componentType: 'relational_db', category: 'Data', label: 'Relational DB', glyph: '🗄', defaultWidth: 148, defaultHeight: 76 },
  { componentType: 'nosql_db', category: 'Data', label: 'NoSQL DB', glyph: '⛁', defaultWidth: 148, defaultHeight: 76 },
  { componentType: 'cache', category: 'Data', label: 'Cache (Redis)', glyph: '⚡', defaultWidth: 140, defaultHeight: 72 },
  { componentType: 'object_storage', category: 'Data', label: 'Object Storage', glyph: '🪣', defaultWidth: 148, defaultHeight: 76 },
  { componentType: 'data_warehouse', category: 'Data', label: 'Data Warehouse', glyph: '🏛', defaultWidth: 156, defaultHeight: 76 },

  { componentType: 'queue', category: 'Messaging', label: 'Message Queue', glyph: '▤', defaultWidth: 156, defaultHeight: 72 },
  { componentType: 'event_stream', category: 'Messaging', label: 'Event Stream', glyph: '≋', defaultWidth: 156, defaultHeight: 72 },
  { componentType: 'pubsub', category: 'Messaging', label: 'Pub/Sub Broker', glyph: '✳', defaultWidth: 156, defaultHeight: 72 },

  { componentType: 'client', category: 'Network', label: 'Client', glyph: '💻', defaultWidth: 130, defaultHeight: 72 },
  { componentType: 'browser_mobile', category: 'Network', label: 'Web / Mobile', glyph: '📱', defaultWidth: 148, defaultHeight: 72 },
  { componentType: 'api_gateway', category: 'Network', label: 'API Gateway', glyph: '⛩', defaultWidth: 148, defaultHeight: 72 },
  { componentType: 'load_balancer', category: 'Network', label: 'Load Balancer', glyph: '⇄', defaultWidth: 152, defaultHeight: 72 },
  { componentType: 'cdn', category: 'Network', label: 'CDN', glyph: '🌐', defaultWidth: 136, defaultHeight: 72 },
  { componentType: 'external_api', category: 'Network', label: 'External API', glyph: '☁', defaultWidth: 148, defaultHeight: 72 },

  { componentType: 'server', category: 'Compute', label: 'Server', glyph: '🖥', defaultWidth: 136, defaultHeight: 72 },
  { componentType: 'worker', category: 'Compute', label: 'Worker Node', glyph: '⚙', defaultWidth: 148, defaultHeight: 72 },
  { componentType: 'serverless', category: 'Compute', label: 'Serverless Fn', glyph: 'λ', defaultWidth: 148, defaultHeight: 72 },
  { componentType: 'container_cluster', category: 'Compute', label: 'Container Cluster', glyph: '❖', defaultWidth: 164, defaultHeight: 76 },

  { componentType: 'llm', category: 'AI', label: 'LLM / Model', glyph: '🧠', defaultWidth: 148, defaultHeight: 72 },
  { componentType: 'embedding_model', category: 'AI', label: 'Embedding Model', glyph: '⋮', defaultWidth: 156, defaultHeight: 72 },
  { componentType: 'vector_db', category: 'AI', label: 'Vector DB', glyph: '⬡', defaultWidth: 148, defaultHeight: 76 },
  { componentType: 'agent_tool', category: 'AI', label: 'Agent / Tool', glyph: '🤖', defaultWidth: 148, defaultHeight: 72 },
];

export const PALETTE_CATEGORIES = [
  'Network',
  'Compute',
  'Messaging',
  'Data',
  'AI',
  'General',
] as const;
