import type { Edge, Node } from '@xyflow/svelte';
import type { ASTNode } from '#lib/types/api';

export interface AstFlowNodeData extends Record<string, unknown> {
	nodeType: string;
	label: string;
	df: number | null;
	optimizationBadges: string[];
	executionOrder: number | null;
	isNegatedDiffBranch: boolean;
}

const NODE_WIDTH = 210;
const HORIZONTAL_GAP = 36;
const VERTICAL_STEP = 124;

interface SubtreeMeasure {
	ast: ASTNode;
	width: number;
	children: SubtreeMeasure[];
}

function measureSubtree(ast: ASTNode): SubtreeMeasure {
	if (!ast.children || ast.children.length === 0) {
		return { ast, width: NODE_WIDTH, children: [] };
	}
	const measuredChildren = ast.children.map(measureSubtree);
	const totalChildrenWidth =
		measuredChildren.reduce((acc, c) => acc + c.width, 0) +
		HORIZONTAL_GAP * Math.max(0, measuredChildren.length - 1);
	return {
		ast,
		width: Math.max(NODE_WIDTH, totalChildrenWidth),
		children: measuredChildren
	};
}

function parseOptimizationBadges(ast: ASTNode): string[] {
	const badges: string[] = [];
	if (ast.label.includes('De Morgan')) badges.push('De Morgan NNF');
	if (ast.label.includes('sorted df')) badges.push('Sorted by df ↑');
	if (ast.label.includes('diff')) badges.push('A \\ B Diff');
	return badges;
}

/**
 * Deterministic hierarchical tree layout converting ViSearch AST JSON into Svelte Flow v2 nodes/edges.
 */
export function buildAstFlowGraph(
	root: ASTNode | null | undefined,
	idPrefix = 'ast'
): { nodes: Node<AstFlowNodeData>[]; edges: Edge[] } {
	if (!root) {
		return { nodes: [], edges: [] };
	}

	const measured = measureSubtree(root);
	const nodes: Node<AstFlowNodeData>[] = [];
	const edges: Edge[] = [];
	let seq = 0;

	function place(
		subtree: SubtreeMeasure,
		centerX: number,
		depth: number,
		parentId: string | null,
		childIndex: number | null,
		parentIsAndDiff: boolean,
		parentHasSortedDf: boolean
	): void {
		const id = `${idPrefix}-${seq++}`;
		const { ast } = subtree;
		const badges = parseOptimizationBadges(ast);
		const isDiffParent = ast.type === 'AND' && ast.label.includes('diff');
		const hasSortedDf = ast.type === 'AND' && ast.label.includes('sorted df');
		const isNegatedDiffBranch = parentIsAndDiff && ast.type === 'NOT';

		nodes.push({
			id,
			type: 'astNode',
			position: {
				x: Math.round(centerX - NODE_WIDTH / 2),
				y: depth * VERTICAL_STEP
			},
			data: {
				nodeType: isNegatedDiffBranch ? 'DIFF_NOT' : ast.type,
				label: ast.label,
				df: ast.df,
				optimizationBadges: badges,
				executionOrder: parentHasSortedDf && childIndex !== null ? childIndex + 1 : null,
				isNegatedDiffBranch
			}
		});

		if (parentId !== null) {
			edges.push({
				id: `${parentId}->${id}`,
				source: parentId,
				target: id,
				type: 'smoothstep',
				label: isNegatedDiffBranch ? 'exclude (A \\ B)' : undefined,
				style: isNegatedDiffBranch
					? 'stroke: var(--destructive); stroke-width: 1.75; stroke-dasharray: 5 3;'
					: 'stroke: var(--muted-foreground); stroke-width: 1.5;'
			});
		}

		if (subtree.children.length === 0) return;

		const totalChildrenWidth =
			subtree.children.reduce((acc, c) => acc + c.width, 0) +
			HORIZONTAL_GAP * (subtree.children.length - 1);
		let cursorLeft = centerX - totalChildrenWidth / 2;

		subtree.children.forEach((child, idx) => {
			const childCenter = cursorLeft + child.width / 2;
			place(child, childCenter, depth + 1, id, idx, isDiffParent, hasSortedDf);
			cursorLeft += child.width + HORIZONTAL_GAP;
		});
	}

	place(measured, 0, 0, null, null, false, false);
	return { nodes, edges };
}
