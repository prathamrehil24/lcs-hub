<sch:schema xmlns:sch="http://purl.oclc.org/dsdl/schematron"  xmlns:iccmeta="https://schema.iccsafe.org/schematron/meta" queryBinding="xslt3" iccmeta:schema-version="1.25.00"
    xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"
    xmlns:sqf="http://www.schematron-quickfix.com/validator/process">
    <sch:ns uri="http://www.w3.org/2001/XMLSchema-instance" prefix="xsi"/>
    <sch:ns uri="https://schema.iccsafe.org/book/schema/1.0" prefix="icc"/>
    <sch:ns uri="http://www.w3.org/1998/Math/MathML" prefix="m"/>
    
    <sch:let name="book-id" value="/publication/volume/metadata/meta[@name = 'publication-id']"/>
    <sch:let name="book-type" value="/publication/volume/metadata/meta[@name = 'put-type']"/>
    <sch:let name="pub-id" value="/icc:publication/icc:volume[1]/icc:metadata/icc:meta[@name = 'publication-id']/text()"/>
    <sch:let name="ruleset" value="/icc:publication/icc:volume[1]/icc:metadata/icc:meta[@name='schematron-ruleset']/text()"/>

<!-- ==========================================================================   -->
<!--                       Version BC01.00.00                                     -->
<!-- ==========================================================================   -->
<!--01/28/26   Check for empty XML files                                          -->
<!--01/28/26    Publication-id must not contain 'p' versions                      -->
<!--01/28/26    Rule to check mime-type and rendition values for Images           -->
<!--01/28/26    Must have Schematron version                                      -->
<!--01/28/26    Must have schematron-ruleset                                      -->
<!--01/28/26    Rule to check comments in the XML document                        -->
<!--01/28/26    Url must start with http or https                                 -->
<!--01/28/26    Valid schematron-ruleset values                                   -->
<!--02/23/26    def-item/term must have non-whitespace text                       -->
<!--02/23/26    Equation number,label must have non-whitespace text               -->
<!--02/23/26    Figure number, title must have non-whitespace text                -->
<!--02/23/26    Index title must have non-whitespace text                         -->
<!--02/23/26    All Level rules - if label or number exists then they must have   -->
<!--            non-whitespace text otherwise title must have non-whitespace text -->
<!--02/23/26    Preface title must have non-whitespace text                       -->
<!--02/23/26    Primaryie term must have non-whitespace text                      -->
<!--02/23/26    Promulgator acronym must have non-whitespace text                 -->
<!--02/23/26    Publication-id in meta must have non-whitespace text and should   --> 
<!--            match the pattern of Capital letters, year, V, number dot number  -->
<!--02/23/26    Sections - if label or number exists then they must have          -->
<!--            non-whitespace text otherwise title must have non-whitespace text -->
<!--02/23/26    Ref label, title must have non-whitespace text                    -->
<!--02/23/26    Table number, title must have non-whitespace text                 -->    
<!-- ==========================================================================   -->
<!--                       Version BC01.00.01                                     -->
<!-- ==========================================================================   --> 
<!--03/10/26    Regex expression updated to check publication-id validity         --> 
<!-- ==========================================================================   -->
<!--                       Version BC01.00.02                                     -->
<!-- ==========================================================================   --> 
<!--03/10/26    Restricting checking the publication-id value to only Id in the   
publication element and rule added to check if the id element matches metadata publication-id         --> 
<!-- ==========================================================================   -->
<!--                       Version BC01.00.03                                     -->
<!-- ==========================================================================   --> 
<!--04/02/26    Updated ref-check rule to make title optional in titlegroup       -->
<!--            if Promulgator has orgname or address                             --> 
<!-- ==========================================================================   -->
<!--                       Version BC01.00.04                                     -->
<!-- ==========================================================================   -->
<!--04/06/26    Updated publication-id validation expression                     --> 
<!-- ==========================================================================   -->
<!--                       Version BC01.00.05                                     -->
<!-- ==========================================================================   -->
<!--04/27/26    Updated publication-id validation expression                     --> 
<!-- ==========================================================================   -->
<!--                       Version BC01.00.06                                     -->
<!-- ==========================================================================   -->
<!--04/30/26    Added Schematron rule to ensure each titlegroup child appears only once -->
<!-- ==========================================================================   -->
<!--                       Version BC01.00.07                                     -->
<!-- ==========================================================================   -->
<!--05/03/26    Updated publication-id validation expression                     --> 
<!-- ==========================================================================   -->
<!--                       Version BC01.00.08                                     -->
<!-- ==========================================================================   -->
<!--05/12/26    Number must contain one letter or number                          --> 
<!--05/12/26    Number must not contain table, figure, equation, appendix, article, chapter, division, or section -->
<!-- ==========================================================================   -->
<!--                       Version BC01.00.09                                     -->
<!-- ==========================================================================   -->
<!--06/03/26    Updated publication-id validation expression                     --> 


    <sch:title>ICC Legacy Schematron</sch:title>
    <sch:pattern id="validate-schema-location-BC">
        <!-- Set the context to the root element, assuming the root is 'publication' -->
        <sch:rule context="icc:publication">
            <sch:assert test="not(@xsi:schemaLocation != 'https://schema.iccsafe.org/book/schema/1.0 ../../SchemaDevelopment/Schema2.0/schema/icc-schema.xsd')">
                [ERROR]The xsi:schemaLocation must be 'https://schema.iccsafe.org/book/schema/1.0 ../../SchemaDevelopment/Schema2.0/schema/icc-schema.xsd'.
            </sch:assert>
        </sch:rule>
    </sch:pattern>

    <sch:pattern id="no-text-in-document">
  <sch:rule context="/">
    <sch:assert test="boolean(//text()[normalize-space()][not(ancestor::icc:metadata)])">
      [ERROR] This XML document contains no text content.
    </sch:assert>
  </sch:rule>
</sch:pattern> 

    <sch:pattern id="publication-id-format">
    <sch:rule context="*:publication[@id]">
        <sch:let name="publicationId" value="@id"/>
        <sch:let name="abbreviation" value="'^(\p{Lu}{2,}|\p{Lu}{3,}\p{Nd}{3,}\p{Lu}?\.?)(-?\p{Nd}|\p{Nd}HP|Green|Bellevue(B|ExB|F|M|R)C|[DB]?W)?'" />
        <sch:let name="year" value="'(19|20)\p{Nd}{2}\p{Nd}?'" />
        <sch:let name="suffixes" value="'(A|CU|ER|RA|U|SC|SU|SUP|UP|PDF|COMM|E\p{Nd}+|ER\p{Nd}+|ES\p{Nd}|R\p{Nd}+|S\p{Nd}|V\p{Nd}(SUP|ES\p{Nd})?|NY\p{Nd}?)?'" />
        <sch:let name="version" value="'(V\p{Nd}+\.\p{Nd})?$'" />
        <sch:let name="regexp" value="concat($abbreviation, $year, $suffixes, $version)" />
        <sch:assert test="matches($publicationId, $regexp)">
        [ERROR] publication/@id "<sch:value-of select="$publicationId"/>" is invalid. It must match the expected publication ID pattern.
    </sch:assert>
    <sch:assert test="$publicationId = $pub-id">
        [ERROR] Id in the publication element "<sch:value-of select="$publicationId"/>" does not match metadata publication-id "<sch:value-of select="$pub-id"/>".
    </sch:assert>
</sch:rule>
</sch:pattern>

<sch:pattern id="exclude-words-from-number">
    <sch:rule context="icc:number">
        
        <sch:let name="numText" value="lower-case(string(.))"/>
        <sch:assert test=" not(matches($numText,'^(table|figure|equation|appendix|article|chapter|division|section)(\s|$)'))">
           [ERROR] The &lt;number&gt; element must not contain the words: table, figure, equation, appendix, article, chapter, division, or section.
        </sch:assert>
        <sch:assert test="matches(string(.), '[\p{L}\p{Nd}]')">
            [ERROR] The &lt;number&gt; element must contain at least one letter or one number.
        </sch:assert>
    </sch:rule>
</sch:pattern>


    <sch:pattern id="img-rendition-check">
    <sch:rule context="icc:img[not(ancestor::icc:frontmatter)]">
        <sch:assert test="not(@rendition) or @rendition = ('HiRes', 'map-image', 'webOriginal', 'web-image', 'parent-image')">
            [ERROR] The rendition attribute of the img element with src '<sch:value-of select="@src"/>' has an invalid value '<sch:value-of select="@rendition"/>'.
        </sch:assert>

         <sch:assert test="not(@mime-type) or @mime-type = ('image/svg',
                                                'image/svg+xml',
                                                'image/jpg',
                                                'image/png')">
                    [Error] Only mime-types of "image/svg", "mime-type="image/jpg", "mime-type="image/svg+xml", or "mime-type="image/png"
                    are allowed.  The mime-type is '<sch:value-of select="@mime-type"/>'. 
                </sch:assert>
 
                <!-- Catch img elements with mime-type="image/jpg" but src ends with ".svg" -->
                <sch:assert test="not(@mime-type = 'image/jpg' and ends-with(@src, '.svg'))">
            [WARNING]   The img element has mime-type="image/jpg" but the src attribute is pointing to an SVG file (".svg"). Please correct the mime-type.
            </sch:assert>
            
    </sch:rule>
</sch:pattern>

<sch:pattern id="titlegroup-check">
<sch:rule context="icc:titlegroup">
            <!-- Ensure that there is at most one super-title -->
            <sch:assert test="count(icc:super-title) &lt;= 1">
                [Error]: The titlegroup must contain at most one super-title.
                ID: <sch:value-of select="../@id"/>.
            </sch:assert>
            <!-- Ensure that there is at most one title -->
            <sch:assert test="count(icc:title) &lt;= 1">
                [Error]: The titlegroup must contain at most one title.
                ID: <sch:value-of select="../@id"/>.
            </sch:assert>

            <!-- Ensure that there is at most one number -->
            <sch:assert test="count(icc:number) &lt;= 1">
                [Error]: The titlegroup must contain at most one number.
                ID: <sch:value-of select="../@id"/>.
            </sch:assert>

            <!-- Ensure that there is at most one label -->
            <sch:assert test="count(icc:label) &lt;= 1">
                [Error]: The titlegroup must contain at most one label.
                ID: <sch:value-of select="../@id"/>.
            </sch:assert>

            <!-- Ensure that there is at most one committee-desig -->
            <sch:assert test="count(icc:committee-desig) &lt;= 1">
                [Error]: The titlegroup must contain at most one committee-desig.
                ID: <sch:value-of select="../@id"/>.
            </sch:assert>

            <sch:assert test="count(icc:sub-title) &lt;= 1">
                [Error]: The titlegroup must contain at most one sub-title.
                ID: <sch:value-of select="../@id"/>.
            </sch:assert>
        </sch:rule>
        </sch:pattern>

<sch:pattern id="def-item-term-check">
    <sch:rule context="icc:def-item">
        <sch:assert test="normalize-space(icc:term) != ''">
           [ERROR] The &lt;term&gt; element inside &lt;def-item&gt; (id="<sch:value-of select="@id"/>") must contain non-whitespace text.
        </sch:assert>
    </sch:rule>
</sch:pattern>

<sch:pattern id="equation-check">
    <sch:rule context="icc:equation">
        <sch:assert test="(icc:number[normalize-space(.) != '']) or (icc:label[normalize-space(.) != ''])">
            [ERROR] &lt;equation&gt; (id="<sch:value-of select="@id"/>") must contain at least one of &lt;number&gt; or &lt;label&gt; with non-whitespace text.
        </sch:assert>
    </sch:rule>
</sch:pattern>

<sch:pattern id="figure-check">
    <sch:rule context="icc:figure">
        <sch:assert test="icc:titlegroup/icc:number[normalize-space(.) != '']
            or icc:titlegroup/icc:title[normalize-space(.) != '']">
            [ERROR] &lt;figure&gt; (id="<sch:value-of select="@id"/>") must contain at least one of &lt;number&gt; or &lt;title&gt; with non-whitespace text.
        </sch:assert>
    </sch:rule>
</sch:pattern>

<sch:pattern id="index-check">
    <sch:rule context="icc:index">
        <sch:assert test="icc:titlegroup/icc:title[normalize-space(.) != '']">
            [ERROR] &lt;index&gt; (id="<sch:value-of select="@id"/>") must contain at least one &lt;title&gt; with non-whitespace text.
        </sch:assert>
    </sch:rule>
</sch:pattern>

<sch:pattern id="preface-check">
    <sch:rule context="icc:preface">
        <sch:assert test="normalize-space(icc:titlegroup/icc:title) != ''">
            [ERROR] &lt;preface&gt; (id="<sch:value-of select="@id"/>") must contain at least one &lt;title&gt; with non-whitespace text.
        </sch:assert>
    </sch:rule>
</sch:pattern>

<sch:pattern id="primaryie-check">
    <sch:rule context="icc:primaryie">
        <sch:assert test="normalize-space(icc:term) != ''">
            [ERROR] &lt;primaryie&gt; (id="<sch:value-of select="@id"/>") must contain at least one &lt;term&gt; with non-whitespace text.
        </sch:assert>
    </sch:rule>
</sch:pattern>

<sch:pattern id="promulgator-check">
    <sch:rule context="icc:promulgator">
        <sch:assert test="normalize-space(icc:acronym) != ''">
            [ERROR] &lt;promulgator&gt; (id="<sch:value-of select="@id"/>") must contain at least one &lt;acronym&gt; with non-whitespace text.
        </sch:assert>
    </sch:rule>
</sch:pattern>

<sch:pattern id="ref-check">
    <sch:rule context="icc:ref">
        <sch:assert test="ancestor::icc:promulgator/icc:address/icc:orgname[normalize-space(string(.)) != '']
            or icc:titlegroup/icc:label[normalize-space(.) != ''] or icc:titlegroup/icc:title[normalize-space(.) != '']">
           [ERROR] &lt;ref&gt; (id="<sch:value-of select="@id"/>") must contain at least one of &lt;label&gt; or &lt;title&gt; with non-whitespace text.
        </sch:assert>
    </sch:rule>
</sch:pattern>


<sch:pattern id="table-check">
    <sch:rule context="icc:table">
        <sch:assert test="icc:titlegroup/icc:number[normalize-space(.) != ''] or icc:titlegroup/icc:title[normalize-space(.) != '']">
            [ERROR] &lt;table&gt; (id="<sch:value-of select="@id"/>") must contain at least one of &lt;number&gt; or &lt;title&gt; with non-whitespace text.
        </sch:assert>
    </sch:rule>
</sch:pattern>

<sch:pattern id="publication-check">
    <sch:rule context="icc:publication">
        <sch:let name="pubid" value="normalize-space(icc:volume[1]/icc:metadata/icc:meta[@name='publication-id'])"/>
        <sch:assert test="$pubid != ''">
            [ERROR] Publication-id "<sch:value-of select="$pubid"/>" is required and must contain non-whitespace text.
        </sch:assert>
    </sch:rule>
</sch:pattern>

<sch:pattern id="level-check">
    <sch:rule context="icc:level-1 | icc:level-2 | icc:level-3 | icc:level-4 | icc:level-5 | icc:level-6 | icc:level-7 | icc:level-8 | icc:level-9 | icc:level-10 | icc:level-11">

        <sch:let name="hasLabel"  value="boolean(icc:titlegroup/icc:label)"/>
        <sch:let name="hasNumber" value="boolean(icc:titlegroup/icc:number)"/>
        <sch:let name="title"      value="normalize-space(icc:titlegroup/icc:title)"/>

        <sch:assert test="
            ( ($hasLabel or $hasNumber) and  (normalize-space(icc:titlegroup/icc:label) != '' or normalize-space(icc:titlegroup/icc:number) != '') )
            or ( (not($hasLabel) and not($hasNumber)) and $title != '' )">
           [ERROR] level element (id="<sch:value-of select="@id"/>"): label, number or title must contain non-whitespace text.
        </sch:assert>
    </sch:rule>
</sch:pattern>

<sch:pattern id="section-check">
    <sch:rule context="icc:section">
        <sch:let name="hasLabel"  value="boolean(icc:titlegroup/icc:label)"/>
        <sch:let name="hasNumber" value="boolean(icc:titlegroup/icc:number)"/>
        <sch:let name="title"      value="normalize-space(icc:titlegroup/icc:title)"/>

        <sch:assert test="
            ( ($hasLabel or $hasNumber) and  (normalize-space(icc:titlegroup/icc:label) != '' or normalize-space(icc:titlegroup/icc:number) != '') )
            or ( (not($hasLabel) and not($hasNumber)) and $title != '' )">
           [ERROR] level element (id="<sch:value-of select="@id"/>"): label, number or title must contain non-whitespace text.
        </sch:assert>
    </sch:rule>
</sch:pattern>

    <sch:pattern id="ICCRoot-BC">
       
        <sch:rule context="icc:publication">
            <sch:assert test="@schematron-version">
                [ERROR] The publication element must have a schematron-version.
            </sch:assert>
        </sch:rule>

        <sch:rule context="icc:metadata">
            <!-- Check for presence of meta[@name='schematron-ruleset'] -->
            <sch:assert test="//icc:meta[@name='schematron-ruleset']">
                [ERROR] 'schematron-ruleset' is missing from the document.
            </sch:assert>
        </sch:rule>
    
        <sch:rule context="icc:level-1">
            <sch:report test="not(@role = 'chapter' or @role = 'part' or @role = 'references' or @role = 'appendix' or @role='errata')">
                [Error] A 'level-1' must have a role attribute equal to either 'chapter' or 'part' or 'references' or 'appendix' or 'errata'.
                ID: "<sch:value-of select="@id"/>".
            </sch:report>
        </sch:rule>
    
       <!-- Check for any comments in the XML -->
        <sch:rule context="comment()">
            <sch:assert test="false()">
                [Warning] Comments are not allowed in the XML document. Found comment: '<sch:value-of select="."/>'.
            </sch:assert>
        </sch:rule>

        <!--Check to see valid structure for URLs-->
        <sch:rule context="icc:url[@href]">
            <sch:assert test="not(starts-with(@href, 'www.http') or starts-with(@href, 'www.https'))">
                [ERROR] The URL '<sch:value-of select="@href"/>' must not start with 'www.http' or 'www.https'.
            </sch:assert>
        </sch:rule>
   
	<!--Rule to check insert is not nested-->
         <sch:rule context="icc:insert">
            <!--Check to see if data-changed value is correct for schematron-ruleset-->
            <sch:assert test="not(//icc:meta[@name='schematron-ruleset']) or 
                        //icc:meta[@name='schematron-ruleset'][text()!='I-Code' and text()!='I-Code Commentary' and text()!='Custom State Code' and text()!='Custom Local Code'] or
                        (@data-changed = 'changed_level0' and //icc:meta[@name='schematron-ruleset'][text()='I-Code' or text()='I-Code Commentary']) or 
                        ((@data-changed = 'changed_level0' or @data-changed = 'changed_level1') and //icc:meta[@name='schematron-ruleset'][text()='Custom State Code']) or 
                    ((@data-changed = 'changed_level0' or @data-changed = 'changed_level1' or @data-changed = 'changed_level2') and //icc:meta[@name='schematron-ruleset'][text()='Custom Local Code'])">                
                    [ERROR] The data-changed attribute must be 'changed_level0' for schematron-ruleset 'I-Code' or 'I-Code Commentary', 
                'changed_level0, changed_level1' for 'Custom State Code', or 'changed_level0, changed_level1, changed_level2' for 'Custom Local Code'.
            </sch:assert>
        </sch:rule>

        <!--Check to see if data-changed value is correct for schematron-ruleset-->
        <sch:rule context="icc:delete">
            <sch:assert test="not(//icc:meta[@name='schematron-ruleset']) or 
                        //icc:meta[@name='schematron-ruleset'][text()!='I-Code' and text()!='I-Code Commentary' and text()!='Custom State Code' and text()!='Custom Local Code'] or
                        (@data-changed = 'changed_level0' and //icc:meta[@name='schematron-ruleset'][text()='I-Code' or text()='I-Code Commentary']) or 
                        ((@data-changed = 'changed_level0' or @data-changed = 'changed_level1') and //icc:meta[@name='schematron-ruleset'][text()='Custom State Code']) or 
                    ((@data-changed = 'changed_level0' or @data-changed = 'changed_level1' or @data-changed = 'changed_level2') and //icc:meta[@name='schematron-ruleset'][text()='Custom Local Code'])">                
                    [ERROR] The data-changed attribute must be 'changed_level0' for schematron-ruleset 'I-Code' or 'I-Code Commentary', 
                'changed_level0, changed_level1' for 'Custom State Code', or 'changed_level0, changed_level1, changed_level2' for 'Custom Local Code'.
            </sch:assert>
        </sch:rule>

    </sch:pattern>
</sch:schema>