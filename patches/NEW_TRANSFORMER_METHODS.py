# New transformation methods to add to transformer.py
# Insert these methods after __init__ and before the old transform() method

    def set_source_xml(self, source_root: etree._Element):
        """
        Set source XML root for transformation.
        
        Args:
            source_root: Root element of source XML v1.0
        """
        self.source_xml = source_root
    
    def transform_from_source(
        self,
        source_root: etree._Element
    ) -> etree._Element:
        """
        Transform XML v1.0 source directly to XML v2.0.
        
        This is the main entry point for standard-compliant transformation.
        It builds the complete skeleton and populates it with transformed content.
        
        Per ICC_XML2_Agent_Standard.md Section 3:
        <publication>
            <volume>
                <metadata> (REQUIRED)
                <titlegroup> (REQUIRED)
                <frontmatter> (REQUIRED)
                <body> (REQUIRED)
                <backmatter> (CONDITIONAL)
        
        Args:
            source_root: Root element of XML v1.0 source
            
        Returns:
            Root <publication> element with complete XML v2.0 structure
        """
        logger.info("Starting ICC XML 2.0 standard-compliant transformation")
        
        # Store source for later reference
        self.source_xml = source_root
        
        # Step 1: Extract metadata from source
        self.metadata = self.metadata_extractor.extract_from_source(
            source_root,
            self.source_file_name
        )
        
        publication_id = self.metadata.get('publication-id', 'UNKNOWN')
        logger.info(f"Publication ID: {publication_id}")
        
        # Initialize change tracker with publication ID
        self.change_tracker = ChangeTracker(publication_id)
        
        # Step 2: Build complete skeleton
        root = self.skeleton_builder.build_complete_skeleton(
            publication_id=publication_id,
            volume_number=1,
            metadata=self.metadata,
            volume_title=self.metadata.get('title')
        )
        
        # Step 3: Get volume element
        volume = root.find(f'{{{self.ICC_NAMESPACE}}}volume')
        if volume is None:
            raise TransformerError("Failed to create volume element")
        
        # Step 4: Get frontmatter and populate it
        frontmatter = volume.find(f'{{{self.ICC_NAMESPACE}}}frontmatter')
        if frontmatter is not None:
            self._populate_frontmatter(frontmatter, source_root)
        
        # Step 5: Get body and populate it
        body = volume.find(f'{{{self.ICC_NAMESPACE}}}body')
        if body is not None:
            self._populate_body(body, source_root)
        
        # Step 6: Check if backmatter is needed
        if self._has_backmatter(source_root):
            backmatter_id = f"{publication_id}_Vo1_Bm"
            backmatter = self.skeleton_builder.create_backmatter(volume, backmatter_id)
            self._populate_backmatter(backmatter, source_root)
        
        logger.info(f"Transformation complete: {self.element_count} elements created")
        return root
    
    def _populate_frontmatter(
        self,
        frontmatter: etree._Element,
        source_root: etree._Element
    ):
        """
        Populate frontmatter section from source.
        
        Per Section 7: Frontmatter Rules
        - <copyright-page> (already created by skeleton)
        - <preface> (CONDITIONAL)
        - <section> elements (CONDITIONAL)
        
        Args:
            frontmatter: <frontmatter> element
            source_root: Source XML root
        """
        logger.debug("Populating frontmatter")
        
        # Find frontmatter content in source
        frontmatter_sections = source_root.xpath(
            '//section[@class="preface"] | //section[@class="introduction"] | '
            '//div[@class="preface"] | //div[@class="frontmatter"] | '
            '//section[contains(@epub:type, "preface")] | //section[contains(@epub:type, "frontmatter")]',
            namespaces={'epub': 'http://www.idpf.org/2007/ops'}
        )
        
        for section in frontmatter_sections:
            self._transform_frontmatter_section(frontmatter, section)
    
    def _populate_body(
        self,
        body: etree._Element,
        source_root: etree._Element
    ):
        """
        Populate body section with chapters and content.
        
        Per Section 6: Structural Transformation Rules
        <body> contains <level-1 role="chapter"> elements
        
        Args:
            body: <body> element
            source_root: Source XML root
        """
        logger.debug("Populating body")
        
        # Find chapter-level content
        chapters = source_root.xpath(
            '//section[contains(@class, "chapter")] | //div[contains(@class, "chapter")] | '
            '//section[contains(@epub:type, "chapter")] | //section[contains(@epub:type, "bodymatter")]//section',
            namespaces={'epub': 'http://www.idpf.org/2007/ops'}
        )
        
        if chapters:
            for chapter in chapters:
                self._transform_chapter(body, chapter)
        else:
            # Fallback: transform all top-level sections
            logger.warning("No chapters found, transforming all content")
            self._transform_generic_content(body, source_root)
    
    def _populate_backmatter(
        self,
        backmatter: etree._Element,
        source_root: etree._Element
    ):
        """
        Populate backmatter section.
        
        Args:
            backmatter: <backmatter> element
            source_root: Source XML root
        """
        logger.debug("Populating backmatter")
        
        # Find backmatter sections
        backmatter_sections = source_root.xpath(
            '//section[@class="index"] | //section[@class="references"] | '
            '//div[@class="backmatter"] | //section[contains(@epub:type, "index")] | '
            '//section[contains(@epub:type, "backmatter")]',
            namespaces={'epub': 'http://www.idpf.org/2007/ops'}
        )
        
        for section in backmatter_sections:
            self._transform_backmatter_section(backmatter, section)
    
    def _has_backmatter(self, source_root: etree._Element) -> bool:
        """
        Check if source has backmatter content.
        
        Args:
            source_root: Source XML root
            
        Returns:
            True if backmatter exists
        """
        backmatter_sections = source_root.xpath(
            '//section[@class="index"] | //section[@class="references"] | '
            '//section[@class="backmatter"] | //div[@class="backmatter"] | '
            '//section[contains(@epub:type, "index")] | //section[contains(@epub:type, "backmatter")]',
            namespaces={'epub': 'http://www.idpf.org/2007/ops'}
        )
        
        return len(backmatter_sections) > 0
    
    def _transform_frontmatter_section(
        self,
        frontmatter: etree._Element,
        source_section: etree._Element
    ):
        """
        Transform a frontmatter section.
        
        Per Section 7.3: Frontmatter Sections
        - disp-level="1" for ALL CAPS titles
        - disp-level="2" for Title Case titles
        - DO NOT change the case of the title text
        
        Args:
            frontmatter: Parent frontmatter element
            source_section: Source section element
        """
        section_id = source_section.get('id', '')
        
        # Create section element
        section = etree.SubElement(frontmatter, f"{{{self.ICC_NAMESPACE}}}section")
        
        if section_id:
            transformed_id = self.id_transformer.transform(section_id)
            section.set('id', transformed_id)
            self.transformed_ids[section_id] = transformed_id
        
        # Determine disp-level from title
        title_elem = source_section.find('.//h1 | .//h2 | .//h3')
        if title_elem is not None:
            title_text = ''.join(title_elem.itertext()).strip()
            
            # Check if title is ALL CAPS
            if title_text.isupper():
                section.set('disp-level', '1')
            else:
                section.set('disp-level', '2')
            
            # Add titlegroup
            self.titlegroup_builder.build_titlegroup(section, title=title_text)
        
        # Add body element (required after titlegroup)
        body = etree.SubElement(section, f"{{{self.ICC_NAMESPACE}}}body")
        
        # Transform content
        self._transform_content(body, source_section)
        
        self.element_count += 2  # section + body
    
    def _transform_chapter(
        self,
        body: etree._Element,
        source_chapter: etree._Element
    ):
        """
        Transform a chapter element.
        
        Per Section 6.2: Levels - Decision Logic
        Creates <level-1 role="chapter">
        
        Args:
            body: Parent body element
            source_chapter: Source chapter element
        """
        chapter_id = source_chapter.get('id', '')
        
        # Create level-1 with role="chapter"
        level1 = etree.SubElement(body, f"{{{self.ICC_NAMESPACE}}}level-1")
        level1.set('role', 'chapter')
        
        if chapter_id:
            transformed_id = self.id_transformer.transform(chapter_id)
            level1.set('id', transformed_id)
            self.transformed_ids[chapter_id] = transformed_id
        
        # Extract and build titlegroup
        heading = source_chapter.find('.//h1 | .//h2')
        if heading is not None:
            self.titlegroup_builder.build_from_heading(level1, heading)
        
        # Add body element (required after titlegroup)
        chapter_body = etree.SubElement(level1, f"{{{self.ICC_NAMESPACE}}}body")
        
        # Transform chapter content
        self._transform_content(chapter_body, source_chapter)
        
        self.element_count += 2  # level-1 + body
    
    def _transform_backmatter_section(
        self,
        backmatter: etree._Element,
        source_section: etree._Element
    ):
        """
        Transform a backmatter section.
        
        Args:
            backmatter: Parent backmatter element
            source_section: Source section element
        """
        # Similar to frontmatter sections
        section_id = source_section.get('id', '')
        
        level1 = etree.SubElement(backmatter, f"{{{self.ICC_NAMESPACE}}}level-1")
        
        if section_id:
            transformed_id = self.id_transformer.transform(section_id)
            level1.set('id', transformed_id)
        
        # Extract titlegroup
        heading = source_section.find('.//h1 | .//h2 | .//h3')
        if heading is not None:
            self.titlegroup_builder.build_from_heading(level1, heading)
        
        # Add body
        body = etree.SubElement(level1, f"{{{self.ICC_NAMESPACE}}}body")
        self._transform_content(body, source_section)
        
        self.element_count += 2
    
    def _transform_content(
        self,
        parent: etree._Element,
        source_elem: etree._Element
    ):
        """
        Transform generic content recursively.
        
        Args:
            parent: Parent XML v2.0 element
            source_elem: Source element to transform
        """
        for child in source_elem:
            # Skip already processed elements
            if child.tag in ['h1', 'h2', 'h3', 'h4', 'h5', 'h6']:
                continue  # Already processed in titlegroup
            
            # Transform based on element type
            if child.tag == 'p':
                self._transform_paragraph(parent, child)
            elif child.tag == 'table':
                self._transform_table_element(parent, child)
            elif child.tag in ['ul', 'ol']:
                self._transform_list_element(parent, child)
            elif child.tag in ['section', 'div']:
                self._transform_section_element(parent, child)
            elif child.tag == 'figure':
                self._transform_figure_element(parent, child)
            else:
                # Recursively transform unknown elements
                self._transform_content(parent, child)
    
    def _transform_paragraph(
        self,
        parent: etree._Element,
        source_p: etree._Element
    ):
        """
        Transform paragraph element.
        
        Args:
            parent: Parent element
            source_p: Source <p> element
        """
        p = etree.SubElement(parent, f"{{{self.ICC_NAMESPACE}}}p")
        
        # Copy text content
        if source_p.text:
            p.text = source_p.text
        
        # Transform inline elements
        for child in source_p:
            self._transform_inline_element(p, child)
        
        self.element_count += 1
    
    def _transform_inline_element(
        self,
        parent: etree._Element,
        source_elem: etree._Element
    ):
        """
        Transform inline elements.
        
        Per Section 12: Inline Element Mapping
        
        Args:
            parent: Parent element
            source_elem: Source inline element
        """
        # Map common inline elements
        inline_map = {
            'em': 'emphasis',
            'i': 'emphasis',
            'strong': 'emphasis',
            'b': 'emphasis',
            'sup': 'sup',
            'sub': 'sub',
        }
        
        target_tag = inline_map.get(source_elem.tag, 'inline')
        elem = etree.SubElement(parent, f"{{{self.ICC_NAMESPACE}}}{target_tag}")
        
        # Set type for strong/bold
        if source_elem.tag in ['strong', 'b']:
            elem.set('type', 'bold')
        
        # Copy text
        if source_elem.text:
            elem.text = source_elem.text
        
        # Handle children
        for child in source_elem:
            self._transform_inline_element(elem, child)
        
        # Copy tail
        if source_elem.tail and parent is not None:
            prev = elem.getprevious()
            if prev is not None:
                prev.tail = (prev.tail or '') + source_elem.tail
            else:
                parent.text = (parent.text or '') + source_elem.tail
    
    def _transform_table_element(
        self,
        parent: etree._Element,
        source_table: etree._Element
    ):
        """
        Transform table to CALS structure.
        
        Args:
            parent: Parent element
            source_table: Source <table> element
        """
        # Extract table metadata
        table_id = source_table.get('id')
        table_number = None
        table_title = None
        
        # Look for figcaption or caption
        caption = source_table.find('.//caption | .//figcaption')
        if caption is not None:
            caption_text = ''.join(caption.itertext()).strip()
            # Parse "TABLE 4-A. Title text"
            match = re.match(r'TABLE\s+([\d\-A-Z]+)\.?\s*(.*)', caption_text, re.IGNORECASE)
            if match:
                table_number = match.group(1)
                table_title = match.group(2).strip() if match.group(2) else None
        
        # Transform using TableTransformer
        cals_table = self.table_transformer.transform_table(
            source_table,
            table_id=table_id,
            has_number=bool(table_number),
            table_number=table_number,
            table_title=table_title
        )
        
        parent.append(cals_table)
        self.element_count += 1
    
    def _transform_list_element(
        self,
        parent: etree._Element,
        source_list: etree._Element
    ):
        """
        Transform list element.
        
        Per Section 11: List Rules
        
        Args:
            parent: Parent element
            source_list: Source <ul> or <ol> element
        """
        # Determine list type
        if source_list.tag == 'ol':
            list_elem = etree.SubElement(parent, f"{{{self.ICC_NAMESPACE}}}ol")
            list_elem.set('type', 'custom')  # All ol use type="custom"
        else:
            list_elem = etree.SubElement(parent, f"{{{self.ICC_NAMESPACE}}}ul")
            list_elem.set('type', 'disc')  # Default ul type
        
        # Transform list items
        for li in source_list.findall('./li'):
            li_elem = etree.SubElement(list_elem, f"{{{self.ICC_NAMESPACE}}}li")
            
            # For ordered lists, add label
            if source_list.tag == 'ol':
                # Extract or generate label
                label_text = li.get('value', '1.')
                label = etree.SubElement(li_elem, f"{{{self.ICC_NAMESPACE}}}label")
                label.text = label_text
            
            # Transform list item content
            self._transform_content(li_elem, li)
        
        self.element_count += 1
    
    def _transform_section_element(
        self,
        parent: etree._Element,
        source_section: etree._Element
    ):
        """
        Transform section/div element to appropriate level.
        
        Args:
            parent: Parent element
            source_section: Source section/div element
        """
        # Determine level based on parent
        parent_tag = parent.tag.split('}')[-1] if '}' in parent.tag else parent.tag
        
        if parent_tag == 'body':
            level_num = 2  # Under body, start at level-2
        elif parent_tag.startswith('level-'):
            current_level = int(parent_tag.split('-')[1])
            level_num = current_level + 1
        else:
            level_num = 2  # Default
        
        # Create level element
        level = etree.SubElement(parent, f"{{{self.ICC_NAMESPACE}}}level-{level_num}")
        
        # Set ID if present
        section_id = source_section.get('id')
        if section_id:
            transformed_id = self.id_transformer.transform(section_id)
            level.set('id', transformed_id)
            self.transformed_ids[section_id] = transformed_id
        
        # Check for heading to build titlegroup
        heading = source_section.find('.//h1 | .//h2 | .//h3 | .//h4')
        if heading is not None:
            self.titlegroup_builder.build_from_heading(level, heading)
        
        # Add body
        level_body = etree.SubElement(level, f"{{{self.ICC_NAMESPACE}}}body")
        
        # Transform content
        self._transform_content(level_body, source_section)
        
        self.element_count += 2
    
    def _transform_figure_element(
        self,
        parent: etree._Element,
        source_figure: etree._Element
    ):
        """
        Transform figure element.
        
        Args:
            parent: Parent element
            source_figure: Source <figure> element
        """
        figure = etree.SubElement(parent, f"{{{self.ICC_NAMESPACE}}}figure")
        
        # Set ID
        fig_id = source_figure.get('id')
        if fig_id:
            transformed_id = self.id_transformer.transform(fig_id)
            figure.set('id', transformed_id)
        
        # Look for figcaption
        caption = source_figure.find('.//figcaption')
        if caption is not None:
            caption_text = ''.join(caption.itertext()).strip()
            # Parse figure number and title
            match = re.match(r'FIGURE\s+([\d\-\.]+)\.?\s*(.*)', caption_text, re.IGNORECASE)
            if match:
                fig_number = match.group(1)
                fig_title = match.group(2).strip() if match.group(2) else None
                self.titlegroup_builder.build_titlegroup(
                    figure,
                    label="FIGURE",
                    number=fig_number,
                    title=fig_title if fig_title else None
                )
        
        # Look for image
        img = source_figure.find('.//img')
        if img is not None:
            mediaobject = etree.SubElement(figure, f"{{{self.ICC_NAMESPACE}}}mediaobject")
            img_elem = etree.SubElement(mediaobject, f"{{{self.ICC_NAMESPACE}}}img")
            
            if img.get('src'):
                img_elem.set('src', img.get('src'))
            if img.get('alt'):
                img_elem.set('alt', img.get('alt'))
            img_elem.set('rendition', 'parent-image')
        
        self.element_count += 1
    
    def _transform_generic_content(
        self,
        parent: etree._Element,
        source_elem: etree._Element
    ):
        """
        Transform generic content when structure is unclear.
        
        Args:
            parent: Parent element
            source_elem: Source element
        """
        for child in source_elem:
            self._transform_content(parent, child)
