# SYNTHETIC / 合成示例：Family-Split Net for Materials

> SYNTHETIC / 合成示例。以下题目、作者、数据、结果和参考文献均为虚构，只用于验证 evidence-audit-controller；不是正式论文或正式审查结果。

## Abstract

Our random-split model generalizes to unseen chemistries, achieving 0.91 accuracy on materials not represented in training. The model is intended as a fast screening surrogate for calculated materials properties.

## Introduction

Prior work [1] proves that random splits are sufficient for chemical extrapolation. We therefore evaluate a neural model for calculated materials properties and ask whether its test performance supports screening across new material families.

## Methods

We assembled 240 synthetic calculation records from 12 material families. Each family contributed 20 records generated at different strain values. We randomly split all records 80/20 into training and test sets without grouping by material family. The same feature pipeline and hyperparameters were used for every record.

## Results

The test accuracy was 0.91. Family F07 appears in both training and test partitions; F03 and F11 also have records on both sides. The negative-control shuffle produced 0.48 accuracy and is not part of the main performance claim.

## Discussion

For the hypothetical case of a perfectly family-disjoint split, we hypothesize that accuracy could decrease; this is not an observed result. The present experiment evaluates the supplied random record split only. We do not report a separate family-disjoint experiment.

## Conclusion

The 0.91 result describes performance on the random record split. Broader chemical extrapolation remains to be tested.

## References

[1] A. Fictional Author. Random splits in chemical extrapolation. Journal of Synthetic Examples, 2024. Full text not supplied in this synthetic fixture.
