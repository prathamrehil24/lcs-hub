import { ComingSoon } from '../../components/ComingSoon';
import { I } from '../../components/icons';

export function AltTextPptModule() {
  return (
    <ComingSoon
      moduleName="Alt Text PPT"
      description="Scan PowerPoint presentations and generate descriptive alt text for all images, charts, and diagrams."
      icon={<I.Presentation />}
      features={[
        'Upload .pptx files',
        'AI alt text for images, charts, SmartArt, and tables',
        'Slide-by-slide review interface',
        'Export updated .pptx with accessibility metadata',
        'Speaker notes integration',
        'PowerPoint Accessibility Checker compatibility',
      ]}
    />
  );
}
