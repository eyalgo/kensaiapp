---
version: "1.0.0"
---
<!-- The version above is template-file metadata; it is not copied into the instantiated document. -->
<!-- The single source of the threats file's shape. Lands at `<Product path>/docs/threats.md`.

     MODEL-FACING: whoever writes or edits a product's threats file reads this shape and writes the
     file fresh, so everything here may explain itself and none of it survives into the result. No
     script stamps it.

     WHAT THIS FILE OWNS: the file's body and the two sections it holds. Nothing else. Where the file
     sits is `<CORE>/doctrine/setup/kensaiapp_structure.md` § 3 Product. How the security review reads
     each section is the `development-security` skill's. Neither is restated here.

     THE TWO HEADINGS ARE EXACT: Trust boundaries, then Threat classes, each a second-level heading,
     each once. A renamed heading is a missing one, and the review reads its section as not stated.

     A SECTION WITH NOTHING TO NAME holds the one line `None.` and nothing else. This holds for both
     sections: a product with no trust boundary writes it under Trust boundaries, and a product with no
     threat class writes it under Threat classes. A section left empty, or a heading left out, states
     nothing, and the review reads it as not stated rather than as none. -->

# Threats — <product name>

The trust boundaries and threat classes of <product name>, read by its security review.

## Trust boundaries

<each place where data or control crosses from something the product does not trust into something it does, one per item: what crosses, from where, and into what>

## Threat classes

<each class of attack the product resists, one per item, named so that its reviewer can look for it in the code>
