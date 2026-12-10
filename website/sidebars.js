// @ts-check

/** @type {import('@docusaurus/plugin-content-docs').SidebarsConfig} */
const sidebars = {
  docs: [
    'intro',
    'installation',
    'quickstart',
    {
      type: 'category',
      label: 'Core concepts',
      collapsed: false,
      items: [
        'concepts/canonical-text',
        'concepts/spans-and-segments',
        'concepts/chunks',
        'concepts/boundary-index',
        'concepts/passages-and-labels',
      ],
    },
    {
      type: 'category',
      label: 'Guides',
      collapsed: false,
      items: [
        'guides/building-canonical-text',
        'guides/cleaning',
        'guides/chunking-and-alignment',
        'guides/chunk-ids',
        'guides/payloads',
        'guides/document-stores',
        'guides/stitching',
      ],
    },
    {
      type: 'category',
      label: 'API reference',
      items: [
        'api/overview',
        'api/canonical',
        'api/cleaning',
        'api/spans',
        'api/chunk',
        'api/ids',
        'api/boundaries',
        'api/adapters',
        'api/store',
        'api/stitch',
        'api/errors',
      ],
    },
    'design-decisions',
    'roadmap',
    'contributing',
  ],
};

export default sidebars;
